use base64::Engine;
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

pub async fn authorize(
    app_handle: &tauri::AppHandle,
) -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
    let mut state_bytes = [0u8; 16];
    getrandom::getrandom(&mut state_bytes)?;
    let state = base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(state_bytes);

    let (tx, rx) = tokio::sync::oneshot::channel::<std::collections::HashMap<String, String>>();

    let tx = std::sync::Arc::new(tokio::sync::Mutex::new(Some(tx)));

    let callback_state = state.clone();
    let service_fn = hyper::service::make_service_fn(
        move |_socket: &hyper::server::conn::AddrStream| {
            let tx = std::sync::Arc::clone(&tx);
            let state = callback_state.clone();
            async move {
                Ok::<_, std::convert::Infallible>(hyper::service::service_fn(
                    move |request: hyper::Request<hyper::Body>| {
                        let tx = std::sync::Arc::clone(&tx);
                        let state = state.clone();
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
                                .body(hyper::Body::from(
                                    r#"<script>window.open("about:blank","_self").close()</script>"#,
                                ))
                                .unwrap();
                            Ok::<_, std::convert::Infallible>(response)
                        }
                    },
                ))
            }
        },
    );
    let server =
        hyper::Server::try_bind(&"127.0.0.1:0".parse::<std::net::SocketAddr>()?)?.serve(service_fn);
    let local_addr = server.local_addr();

    let (shutdown_tx, shutdown_rx) = tokio::sync::oneshot::channel::<()>();
    let server_handle = tokio::spawn(async move {
        let _ = server
            .with_graceful_shutdown(async move {
                let _ = shutdown_rx.await;
            })
            .await;
    });

    let redirect_uri = format!("http://127.0.0.1:{}", local_addr.port());
    let mut u = url::Url::parse(&format!("{}/login", crate::commands::TAURI_RELEASES_URL))?;
    {
        let mut queries = u.query_pairs_mut();
        queries.append_pair("redirect_uri", &redirect_uri);
        queries.append_pair("state", &state);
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

    let token = params.get("token").ok_or("missing token in callback")?;

    let store = app_handle
        .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
        .build();
    store.set("Auto Update#Token", token.as_str());
    store.save()?;

    Ok(())
}

static UPDATING: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

pub async fn update(
    app_handle: &tauri::AppHandle,
) -> Result<bool, Box<dyn std::error::Error + Send + Sync + 'static>> {
    if UPDATING.swap(true, std::sync::atomic::Ordering::Relaxed) {
        return Err("already updating".into());
    }

    let result = async {
        let store = app_handle
            .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
            .build();
        let token = if requires_authorization(app_handle) {
            if store.get("Auto Update#Token").is_none() {
                authorize(app_handle).await?;
            }
            let Some(serde_json::Value::String(token)) = store.get("Auto Update#Token") else {
                return Err("missing token in store".into());
            };
            Some(token)
        } else {
            None
        };

        let mut builder = app_handle.updater_builder();
        if let Some(token) = &token {
            builder = builder.header("Authorization", format!("Bearer {token}"))?;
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
                if let Some(token) = &token {
                    let https = {
                        use hyper_rustls::ConfigBuilderExt;
                        let config = rustls::ClientConfig::builder()
                            .with_safe_defaults()
                            .with_native_roots()
                            .with_no_client_auth();
                        hyper_rustls::HttpsConnectorBuilder::new()
                            .with_tls_config(config)
                            .https_only()
                            .enable_http1()
                            .build()
                    };
                    let client: hyper::Client<_, hyper::Body> =
                        hyper::Client::builder().build(https);
                    let request = hyper::Request::get(format!(
                        "{}/taurin/latest.json",
                        crate::commands::TAURI_RELEASES_URL
                    ))
                    .header(hyper::header::AUTHORIZATION, format!("Bearer {token}"))
                    // Cloudflare's Browser Integrity Check challenges requests without one: https://developers.cloudflare.com/waf/tools/browser-integrity-check/
                    .header(
                        hyper::header::USER_AGENT,
                        concat!(env!("CARGO_PKG_NAME"), "/", env!("CARGO_PKG_VERSION")),
                    )
                    .body(hyper::Body::empty())?;
                    if client.request(request).await?.status() == hyper::StatusCode::UNAUTHORIZED {
                        store.delete("Auto Update#Token");
                        store.save()?;
                    }
                }
                return Err(tauri_plugin_updater::Error::ReleaseNotFound.into());
            }
            result => result?,
        };
        let Some(update) = update else {
            return Ok(false);
        };
        let bytes = update.download(|_, _| {}, || {}).await?;

        let handle = app_handle.clone();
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
                if !result {
                    return;
                }
                let installed =
                    (|| -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
                        update.install(bytes)?;
                        #[cfg(target_os = "linux")]
                        {
                            use std::os::unix::fs::PermissionsExt;
                            use tauri::Manager;
                            if let Some(appimage) = handle.env().appimage {
                                std::fs::set_permissions(
                                    appimage,
                                    std::fs::Permissions::from_mode(0o755),
                                )?;
                            }
                        }
                        Ok(())
                    })();
                match installed {
                    Ok(()) => handle.restart(),
                    Err(e) => {
                        handle
                            .dialog()
                            .message(e.to_string())
                            .title("Auto Update")
                            .kind(tauri_plugin_dialog::MessageDialogKind::Error)
                            .show(|_| {});
                    }
                }
            });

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
    update(&app_handle).await
}
