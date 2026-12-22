use aws_lc_rs::signature::KeyPair;
use base64::Engine;
use http_body_util::BodyExt;
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_store::StoreExt;
use tauri_plugin_updater::UpdaterExt;

const AUTHORIZE_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(600);

pub fn requires_authorization(app_handle: &tauri::AppHandle) -> bool {
    app_handle
        .config()
        .plugins
        .0
        .get("updater")
        .and_then(|updater| updater.get("endpoints"))
        .and_then(serde_json::Value::as_array)
        .is_some_and(|endpoints| {
            endpoints.iter().any(|endpoint| {
                endpoint.as_str().is_some_and(|endpoint| {
                    endpoint.starts_with(crate::commands::TAURI_RELEASES_URL)
                })
            })
        })
}

fn dpop_key(
    store: &tauri_plugin_store::Store<tauri::Wry>,
) -> Result<aws_lc_rs::signature::EcdsaKeyPair, Box<dyn std::error::Error + Send + Sync + 'static>>
{
    let Some(serde_json::Value::String(pkcs8)) = store.get("Auto Update#DPoP Key") else {
        return Err("missing DPoP key in store".into());
    };
    Ok(aws_lc_rs::signature::EcdsaKeyPair::from_pkcs8(
        &aws_lc_rs::signature::ECDSA_P256_SHA256_FIXED_SIGNING,
        &base64::engine::general_purpose::STANDARD.decode(pkcs8)?,
    )?)
}

// https://www.rfc-editor.org/rfc/rfc7638#section-3.2
fn dpop_jwk(key: &aws_lc_rs::signature::EcdsaKeyPair) -> String {
    // 0x04 followed by x and y: https://www.secg.org/sec1-v2.pdf#subsubsection.2.3.3
    let point = key.public_key().as_ref();
    format!(
        r#"{{"crv":"P-256","kty":"EC","x":"{}","y":"{}"}}"#,
        base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(&point[1..33]),
        base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(&point[33..])
    )
}

// https://www.rfc-editor.org/rfc/rfc9449#section-4.2
fn dpop_proof(
    key: &aws_lc_rs::signature::EcdsaKeyPair,
    htm: &str,
    htu: &str,
    token: Option<&str>,
) -> Result<String, Box<dyn std::error::Error + Send + Sync + 'static>> {
    let mut jti = [0u8; 16];
    getrandom::getrandom(&mut jti)?;
    let header = format!(
        r#"{{"typ":"dpop+jwt","alg":"ES256","jwk":{}}}"#,
        dpop_jwk(key)
    );
    let mut payload = serde_json::json!({
        "jti": base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(jti),
        "htm": htm,
        "htu": htu,
        "iat": std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs(),
    });
    if let Some(token) = token {
        payload["ath"] = base64::engine::general_purpose::URL_SAFE_NO_PAD
            .encode(aws_lc_rs::digest::digest(
                &aws_lc_rs::digest::SHA256,
                token.as_bytes(),
            ))
            .into();
    }
    let input = format!(
        "{}.{}",
        base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(header),
        base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(payload.to_string())
    );
    let signature = key.sign(&aws_lc_rs::rand::SystemRandom::new(), input.as_bytes())?;
    Ok(format!(
        "{input}.{}",
        base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(signature)
    ))
}

fn https_client() -> Result<
    hyper_util::client::legacy::Client<
        hyper_rustls::HttpsConnector<hyper_util::client::legacy::connect::HttpConnector>,
        http_body_util::Full<hyper::body::Bytes>,
    >,
    Box<dyn std::error::Error + Send + Sync + 'static>,
> {
    use hyper_rustls::ConfigBuilderExt;
    let config = rustls::ClientConfig::builder_with_provider(std::sync::Arc::new(
        rustls::crypto::aws_lc_rs::default_provider(),
    ))
    .with_safe_default_protocol_versions()?
    .with_native_roots()?
    .with_no_client_auth();
    Ok(
        hyper_util::client::legacy::Client::builder(hyper_util::rt::TokioExecutor::new()).build(
            hyper_rustls::HttpsConnectorBuilder::new()
                .with_tls_config(config)
                .https_only()
                .enable_http1()
                .build(),
        ),
    )
}

pub async fn authorize(
    app_handle: &tauri::AppHandle,
) -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
    let mut state_bytes = [0u8; 16];
    getrandom::getrandom(&mut state_bytes)?;
    let state = base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(state_bytes);

    let (tx, rx) = tokio::sync::oneshot::channel::<std::collections::HashMap<String, String>>();

    let tx = std::sync::Arc::new(tokio::sync::Mutex::new(Some(tx)));

    let callback_state = state.clone();
    let service_fn =
        hyper::service::service_fn(move |request: hyper::Request<hyper::body::Incoming>| {
            let tx = std::sync::Arc::clone(&tx);
            let state = callback_state.clone();
            async move {
                let query = request.uri().query().unwrap_or("");
                let params: std::collections::HashMap<String, String> =
                    url::form_urlencoded::parse(query.as_bytes())
                        .into_owned()
                        .collect();
                // Anything on this host can reach the port: https://www.rfc-editor.org/rfc/rfc8252#section-8.1
                if params.get("state") == Some(&state)
                    && let Some(tx) = tx.lock().await.take()
                {
                    let _ = tx.send(params);
                }
                let response = hyper::Response::builder()
                    .status(200)
                    .header("Content-Type", "text/html")
                    .body(http_body_util::Full::new(hyper::body::Bytes::from(
                        r#"<script>window.open("about:blank","_self").close()</script>"#,
                    )))
                    .unwrap();
                Ok::<_, std::convert::Infallible>(response)
            }
        });
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await?;
    let local_addr = listener.local_addr()?;

    let (shutdown_tx, mut shutdown_rx) = tokio::sync::oneshot::channel::<()>();
    let server_handle = tokio::spawn(async move {
        let graceful = hyper_util::server::graceful::GracefulShutdown::new();
        loop {
            tokio::select! {
                accepted = listener.accept() => {
                    let (stream, _) = match accepted {
                        Ok(accepted) => accepted,
                        Err(e) if matches!(e.kind(), std::io::ErrorKind::ConnectionRefused | std::io::ErrorKind::ConnectionAborted | std::io::ErrorKind::ConnectionReset) => continue,
                        Err(_) => {
                            tokio::time::sleep(std::time::Duration::from_secs(1)).await;
                            continue;
                        }
                    };
                    let connection = hyper::server::conn::http1::Builder::new()
                        .serve_connection(hyper_util::rt::TokioIo::new(stream), service_fn.clone());
                    let connection = graceful.watch(connection);
                    tokio::spawn(async move {
                        let _ = connection.await;
                    });
                }
                _ = &mut shutdown_rx => break,
            }
        }
        drop(listener);
        graceful.shutdown().await;
    });

    let store = app_handle
        .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
        .build();
    // dpop_jkt protects the authorization code only when each authorization request uses a new key: https://www.rfc-editor.org/rfc/rfc9449#section-10
    let pkcs8 = aws_lc_rs::signature::EcdsaKeyPair::generate_pkcs8(
        &aws_lc_rs::signature::ECDSA_P256_SHA256_FIXED_SIGNING,
        &aws_lc_rs::rand::SystemRandom::new(),
    )?;
    let key = aws_lc_rs::signature::EcdsaKeyPair::from_pkcs8(
        &aws_lc_rs::signature::ECDSA_P256_SHA256_FIXED_SIGNING,
        pkcs8.as_ref(),
    )?;
    let redirect_uri = format!("http://127.0.0.1:{}", local_addr.port());
    let mut u = url::Url::parse(&format!("{}/login", crate::commands::TAURI_RELEASES_URL))?;
    {
        let mut queries = u.query_pairs_mut();
        queries.append_pair("redirect_uri", &redirect_uri);
        queries.append_pair("state", &state);
        queries.append_pair(
            "dpop_jkt",
            &base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(aws_lc_rs::digest::digest(
                &aws_lc_rs::digest::SHA256,
                dpop_jwk(&key).as_bytes(),
            )),
        );
    }
    let uri: String = u.into();

    std::thread::spawn(move || {
        let _ = webbrowser::open(&uri);
    });

    let params = tokio::select! {
        received = rx => received?,
        () = tokio::time::sleep(AUTHORIZE_TIMEOUT) => {
            return Err(format!("no callback on {redirect_uri} within {AUTHORIZE_TIMEOUT:?}").into());
        }
    };
    let _ = shutdown_tx.send(());
    let _ = server_handle.await;

    let code = params.get("code").ok_or("missing code in callback")?;

    #[derive(serde::Deserialize)]
    struct TokenResponse {
        access_token: String,
    }

    let token_url = format!("{}/token", crate::commands::TAURI_RELEASES_URL);
    let request = hyper::Request::post(&token_url)
        .header(
            hyper::header::CONTENT_TYPE,
            "application/x-www-form-urlencoded",
        )
        .header("DPoP", dpop_proof(&key, "POST", &token_url, None)?)
        // Cloudflare's Browser Integrity Check challenges requests without one: https://developers.cloudflare.com/waf/tools/browser-integrity-check/
        .header(
            hyper::header::USER_AGENT,
            concat!(env!("CARGO_PKG_NAME"), "/", env!("CARGO_PKG_VERSION")),
        )
        .body(http_body_util::Full::new(hyper::body::Bytes::from(
            url::form_urlencoded::Serializer::new(String::new())
                .append_pair("grant_type", "authorization_code")
                .append_pair("code", code)
                .append_pair("redirect_uri", &redirect_uri)
                .finish(),
        )))?;
    let response = https_client()?.request(request).await?;
    if response.status() != hyper::StatusCode::OK {
        return Err(format!("POST {token_url} returned {}", response.status()).into());
    }
    let response: TokenResponse =
        serde_json::from_slice(&response.into_body().collect().await?.to_bytes())?;

    // Saved only together with the token, so that a sign-in started concurrently cannot pair it with another key
    store.set(
        "Auto Update#DPoP Key",
        base64::engine::general_purpose::STANDARD.encode(pkcs8.as_ref()),
    );
    store.set("Auto Update#Token", response.access_token);
    store.save()?;

    Ok(())
}

static UPDATING: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

pub async fn update(
    app_handle: &tauri::AppHandle,
    show_window_before_restart: bool,
) -> Result<bool, Box<dyn std::error::Error + Send + Sync + 'static>> {
    if UPDATING.swap(true, std::sync::atomic::Ordering::Relaxed) {
        return Err("already updating".into());
    }

    let result = async {
        let store = app_handle
            .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
            .build();
        let token = if requires_authorization(app_handle) {
            if store.get("Auto Update#Token").is_none()
                || store.get("Auto Update#DPoP Key").is_none()
            {
                authorize(app_handle).await?;
            }
            let Some(serde_json::Value::String(token)) = store.get("Auto Update#Token") else {
                return Err("missing token in store".into());
            };
            Some((token, dpop_key(&store)?))
        } else {
            None
        };
        let latest_json_url = format!("{}/taurin/latest.json", crate::commands::TAURI_RELEASES_URL);

        let mut builder = app_handle.updater_builder();
        if let Some((token, key)) = &token {
            builder = builder
                .header("Authorization", format!("DPoP {token}"))?
                .header(
                    "DPoP",
                    dpop_proof(key, "GET", &latest_json_url, Some(token))?,
                )?;
        }
        // On Windows, install exits the process without tauri::RunEvent::Exit, and this replaces the plugin's default hook that calls cleanup_before_exit: https://github.com/tauri-apps/plugins-workspace/blob/updater-v2.12.0/plugins/updater/src/lib.rs
        let handle = app_handle.clone();
        builder = builder.on_before_exit(move || {
            use tauri_plugin_window_state::AppHandleExt;
            crate::shutdown(&handle);
            let _ = handle.save_window_state(crate::window_state_flags());
            handle.cleanup_before_exit();
        });
        // latest.json's linux-x86_64 and windows-x86_64 entries carry no CUDA backend
        #[cfg(all(target_os = "linux", feature = "cuda"))]
        let builder = builder.target("linux-x86_64-cuda");
        #[cfg(all(target_os = "windows", feature = "cuda"))]
        let builder = builder.target(match tauri::utils::platform::bundle_type() {
            Some(tauri::utils::config::BundleType::Msi) => "windows-x86_64-cuda-msi",
            _ => "windows-x86_64-cuda",
        });
        let update = match builder.build()?.check().await {
            // tauri-plugin-updater reports every non-success status as ReleaseNotFound: https://github.com/tauri-apps/plugins-workspace/blob/updater-v2.12.0/plugins/updater/src/updater.rs
            Err(tauri_plugin_updater::Error::ReleaseNotFound) => {
                if let Some((token, key)) = &token {
                    let request = hyper::Request::get(&latest_json_url)
                        .header(hyper::header::AUTHORIZATION, format!("DPoP {token}"))
                        .header(
                            "DPoP",
                            dpop_proof(key, "GET", &latest_json_url, Some(token))?,
                        )
                        // Cloudflare's Browser Integrity Check challenges requests without one: https://developers.cloudflare.com/waf/tools/browser-integrity-check/
                        .header(
                            hyper::header::USER_AGENT,
                            concat!(env!("CARGO_PKG_NAME"), "/", env!("CARGO_PKG_VERSION")),
                        )
                        .body(http_body_util::Full::default())?;
                    if https_client()?.request(request).await?.status()
                        == hyper::StatusCode::UNAUTHORIZED
                    {
                        store.delete("Auto Update#Token");
                        store.save()?;
                    }
                }
                return Err(tauri_plugin_updater::Error::ReleaseNotFound.into());
            }
            result => result?,
        };
        let Some(mut update) = update else {
            return Ok(false);
        };
        if let Some((token, key)) = &token {
            update.headers.insert(
                "DPoP",
                dpop_proof(key, "GET", update.download_url.as_str(), Some(token))?.parse()?,
            );
        }
        let bytes = update.download(|_, _| {}, || {}).await?;

        let window = if show_window_before_restart {
            use tauri::Manager;
            app_handle.get_webview_window("main")
        } else {
            None
        };
        if let Some(window) = &window {
            window.hide()?;
        }
        let (answer_tx, answer_rx) = tokio::sync::oneshot::channel::<bool>();
        app_handle
            .dialog()
            .message(format!(
                "taurin {} downloaded. Restart to install it?",
                update.version
            ))
            .title("Auto Update")
            .buttons(tauri_plugin_dialog::MessageDialogButtons::OkCancelCustom(
                "Restart".to_string(),
                "Later".to_string(),
            ))
            .show(move |result| {
                let _ = answer_tx.send(result);
            });
        if !answer_rx.await? {
            return Ok(true);
        }
        // restart passes --minimized on to the new process, whose window_state_flags restore no visibility
        if show_window_before_restart {
            store.set("Auto Update#Show Window", true);
            store.save()?;
        }
        let handle = app_handle.clone();
        // on_before_exit runs crate::shutdown, whose blocking_lock panics on a runtime worker
        let installed = tauri::async_runtime::spawn_blocking(
            move || -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
                update.install(bytes)?;
                #[cfg(target_os = "linux")]
                {
                    use std::os::unix::fs::PermissionsExt;
                    use tauri::Manager;
                    if let Some(appimage) = handle.env().appimage {
                        std::fs::set_permissions(appimage, std::fs::Permissions::from_mode(0o755))?;
                    }
                }
                Ok(())
            },
        )
        .await?;
        match installed {
            Ok(()) => app_handle.restart(),
            Err(e) => {
                if show_window_before_restart {
                    store.delete("Auto Update#Show Window");
                    store.save()?;
                }
                if let Some(window) = &window {
                    window.hide()?;
                }
                let (closed_tx, closed_rx) = tokio::sync::oneshot::channel::<bool>();
                app_handle
                    .dialog()
                    .message(e.to_string())
                    .title("Auto Update")
                    .kind(tauri_plugin_dialog::MessageDialogKind::Error)
                    .show(move |result| {
                        let _ = closed_tx.send(result);
                    });
                closed_rx.await?;
            }
        }

        Ok::<bool, Box<dyn std::error::Error + Send + Sync + 'static>>(true)
    }
    .await;

    UPDATING.store(false, std::sync::atomic::Ordering::Relaxed);
    result
}

#[tauri::command]
#[ipc::estringify]
pub async fn check_for_updates(
    app_handle: tauri::AppHandle,
) -> Result<bool, Box<dyn std::error::Error + Send + Sync + 'static>> {
    update(&app_handle, true).await
}
