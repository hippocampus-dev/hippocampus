const CHALLENGE_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(600);

pub struct Client {
    mutex: tokio::sync::Mutex<()>,
    url: String,
    listen_port: u16,
}

impl Client {
    pub fn new(address: &str, listen_port: u16) -> Self {
        Client {
            mutex: tokio::sync::Mutex::new(()),
            url: address.to_string(),
            listen_port,
        }
    }

    pub async fn get_value(&self, cookie_name: &str) -> Result<String, error::Error> {
        let _guard = self.mutex.lock().await;

        let cookie = self.restore(cookie_name);
        if let (Some(value), Some(expires)) = (cookie.get("value"), cookie.get("expires"))
            && let Ok(t) = chrono::DateTime::parse_from_rfc3339(expires)
            && t.with_timezone(&chrono::Utc) > chrono::Utc::now()
        {
            return Ok(value.clone());
        }
        let cookie = self.challenge(cookie_name).await?;
        self.save(cookie_name, &cookie)?;
        cookie
            .get("value")
            .cloned()
            .ok_or_else(|| error::error!("value not found"))
    }

    pub async fn challenge(
        &self,
        cookie_name: &str,
    ) -> Result<std::collections::HashMap<String, String>, error::Error> {
        let (tx, rx) = tokio::sync::oneshot::channel::<std::collections::HashMap<String, String>>();

        let tx = std::sync::Arc::new(tokio::sync::Mutex::new(Some(tx)));

        let service_fn =
            hyper::service::service_fn(move |request: hyper::Request<hyper::body::Incoming>| {
                let tx = std::sync::Arc::clone(&tx);
                async move {
                    let query = request.uri().query().unwrap_or("");
                    let params: std::collections::HashMap<String, String> =
                        url::form_urlencoded::parse(query.as_bytes())
                            .into_owned()
                            .collect();
                    if let Some(tx) = tx.lock().await.take() {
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
        let listener = tokio::net::TcpListener::bind(
            format!("127.0.0.1:{}", self.listen_port).parse::<std::net::SocketAddr>()?,
        )
        .await?;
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

        let mut u = url::Url::parse(&self.url)?;
        {
            let mut queries = u.query_pairs_mut();
            queries.append_pair(
                "redirect_url",
                &format!("http://127.0.0.1:{}", local_addr.port()),
            );
            queries.append_pair("cookie_name", cookie_name);
        }
        let uri: String = u.into();

        eprintln!("Please visit this URL to authorize this application: {uri}");
        std::thread::spawn(move || {
            let _ = webbrowser::open(&uri);
        });

        let cookie = tokio::select! {
            received = rx => received?,
            () = tokio::time::sleep(CHALLENGE_TIMEOUT) => {
                error::bail!(
                    "no callback on http://127.0.0.1:{} within {CHALLENGE_TIMEOUT:?}",
                    local_addr.port()
                );
            }
        };
        let _ = shutdown_tx.send(());
        let _ = server_handle.await;
        Ok(cookie)
    }

    pub fn restore(&self, cookie_name: &str) -> std::collections::HashMap<String, String> {
        if let Ok(content) =
            std::fs::read_to_string(format!("{}/{}", self.directory(), cookie_name))
            && let Ok(map) =
                serde_json::from_str::<std::collections::HashMap<String, String>>(&content)
        {
            return map;
        }
        std::collections::HashMap::new()
    }

    pub fn save(
        &self,
        cookie_name: &str,
        cookie: &std::collections::HashMap<String, String>,
    ) -> Result<(), error::Error> {
        let b = serde_json::to_string(cookie)?;
        let d = self.directory();
        std::fs::create_dir_all(&d)?;
        std::fs::write(format!("{d}/{cookie_name}"), b)?;
        Ok(())
    }

    pub fn directory(&self) -> String {
        // Resolves the same directory as directory() in armyknife/internal/bakery/bakery.go, which shares this cookie file
        if let Ok(xdg_data_home) = std::env::var("XDG_DATA_HOME")
            && !xdg_data_home.is_empty()
        {
            let mut path = std::path::PathBuf::from(xdg_data_home);
            path.push("bakery");
            return path.to_string_lossy().into_owned();
        }

        if let Some(home) = std::env::home_dir() {
            let mut path = home;
            path.push(".local");
            path.push("share");
            path.push("bakery");
            return path.to_string_lossy().into_owned();
        }

        let mut temporary_directory = std::env::temp_dir();
        temporary_directory.push("bakery");
        temporary_directory.to_string_lossy().into_owned()
    }
}
