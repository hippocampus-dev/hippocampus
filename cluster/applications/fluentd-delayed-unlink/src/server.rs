use prometheus::Encoder;

pub async fn serve(
    address: std::net::SocketAddr,
    registry: prometheus::Registry,
    mut signal: tokio::signal::unix::Signal,
) -> std::io::Result<impl std::future::Future<Output = ()>> {
    let listener = tokio::net::TcpListener::bind(address).await?;
    let registry = std::sync::Arc::new(registry);
    let service_fn =
        hyper::service::service_fn(move |request: hyper::Request<hyper::body::Incoming>| {
            let cloned_registry = std::sync::Arc::clone(&registry);
            async move {
                let mut response =
                    hyper::Response::new(http_body_util::Full::<hyper::body::Bytes>::default());
                match (request.method(), request.uri().path()) {
                    (&hyper::Method::GET, "/metrics") => {
                        let metric_families = cloned_registry.gather();
                        let encoder = prometheus::TextEncoder::new();
                        let mut result = Vec::new();
                        if let Ok(()) = encoder.encode(&metric_families, &mut result) {
                            *response.body_mut() = http_body_util::Full::from(result);
                        } else {
                            let status = hyper::StatusCode::INTERNAL_SERVER_ERROR;
                            *response.status_mut() = status;
                            *response.body_mut() = http_body_util::Full::from(
                                status.canonical_reason().unwrap_or_default(),
                            );
                        }
                    }
                    _ => {
                        let status = hyper::StatusCode::NOT_FOUND;
                        *response.status_mut() = status;
                        *response.body_mut() = http_body_util::Full::from(
                            status.canonical_reason().unwrap_or_default(),
                        );
                    }
                }
                Ok::<_, std::convert::Infallible>(response)
            }
        });

    Ok(async move {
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
                    let connection = hyper_util::server::conn::auto::Builder::new(
                        hyper_util::rt::TokioExecutor::new(),
                    )
                    .serve_connection(hyper_util::rt::TokioIo::new(stream), service_fn.clone())
                    .into_owned();
                    let connection = graceful.watch(connection);
                    tokio::spawn(async move {
                        let _ = connection.await;
                    });
                }
                _ = signal.recv() => break,
            }
        }
        drop(listener);
        graceful.shutdown().await;
    })
}
