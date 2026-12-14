//! A tokio-based [Google Cloud Storage] client with authentication, retries, and hedged requests.
//!
//! [Google Cloud Storage]: https://cloud.google.com/storage/docs/json_api/v1
//!
//! # Examples
//!
//! ```rust,ignore
//! let service_account_key: ServiceAccountKey = serde_json::from_str(&key_json)?;
//! let client = Client::builder()
//!     .set_connect_timeout(std::time::Duration::from_millis(100))
//!     .build(service_account_key)?;
//!
//! // Upload
//! client.upload("bucket", "object/path", body).await?;
//!
//! // Download
//! let data = client.download("bucket", "object/path").await?;
//! ```

use std::ops::Add;
use std::str::FromStr;

use http_body_util::BodyExt;
use rsa::pkcs8::DecodePrivateKey;
use tracing_opentelemetry::OpenTelemetrySpanExt;

#[cfg(debug_assertions)]
use elapsed::prelude::*;
use error::context::Context;

pub mod strategy {
    pub use retry::strategy::*;
}

#[derive(Debug)]
pub enum Error {
    NotFound,
    ServiceUnavailable,
    PreconditionFailed,
    InvalidStatusCode(u16, String),
}

impl std::error::Error for Error {}
impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Error::NotFound => {
                write!(f, "not found")
            }
            Error::ServiceUnavailable => {
                write!(f, "service unavailable")
            }
            Error::PreconditionFailed => {
                write!(f, "precondition failed")
            }
            Error::InvalidStatusCode(i, body) => {
                write!(f, "invalid status code: {i} body: {body}")
            }
        }
    }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct ServiceAccountKey {
    #[serde(rename = "type")]
    _type: String,
    project_id: String,
    private_key_id: String,
    private_key: String,
    client_email: String,
    client_id: String,
    auth_uri: String,
    token_uri: String,
    auth_provider_x509_cert_url: String,
    client_x509_cert_url: String,
}

/// <https://cloud.google.com/storage/docs/authentication?hl=ja#oauth-scopes>
#[derive(Clone, Debug, PartialEq, Eq, std::hash::Hash)]
enum Scope {
    ReadOnly,
    ReadWrite,
    #[allow(dead_code)]
    FullControl,
    #[allow(dead_code)]
    CloudPlatformReadOnly,
    #[allow(dead_code)]
    CloudPlatform,
}

impl AsRef<str> for Scope {
    fn as_ref(&self) -> &str {
        match self {
            Scope::ReadOnly => "https://www.googleapis.com/auth/devstorage.read_only",
            Scope::ReadWrite => "https://www.googleapis.com/auth/devstorage.read_write",
            Scope::FullControl => "https://www.googleapis.com/auth/devstorage.full_control",
            Scope::CloudPlatformReadOnly => {
                "https://www.googleapis.com/auth/cloud-platform.read-only"
            }
            Scope::CloudPlatform => "https://www.googleapis.com/auth/cloud-platform",
        }
    }
}

#[derive(Clone, Debug, jwt::Encode, serde::Serialize, serde::Deserialize)]
struct Claims {
    #[serde(flatten)]
    base: jwt::Claims,
    scope: String,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
struct AssertionBody {
    grant_type: String,
    assertion: String,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
struct TokenResponse {
    access_token: String,
    expires_in: u64,
}

#[derive(Clone, Debug)]
struct Token {
    access_token: String,
}

impl From<TokenResponse> for Token {
    fn from(from: TokenResponse) -> Self {
        Self {
            access_token: from.access_token,
        }
    }
}

pub trait RetryStrategy:
    Iterator<Item = std::time::Duration> + std::fmt::Debug + Send + Sync
{
    fn clone_box(&self) -> Box<dyn RetryStrategy>;
}

impl<T> RetryStrategy for T
where
    T: Iterator<Item = std::time::Duration> + std::fmt::Debug + Clone + Send + Sync + 'static,
{
    fn clone_box(&self) -> Box<dyn RetryStrategy> {
        Box::new(self.clone())
    }
}

impl Clone for Box<dyn RetryStrategy> {
    fn clone(&self) -> Self {
        self.as_ref().clone_box()
    }
}

#[derive(Clone, Debug)]
pub struct Client {
    inner: Inner,
    service_account_key: ServiceAccountKey,
    token_cache: swr::Cache<Scope, Token, error::Error>,
    host: hyper::http::Uri,
    without_authentication: bool,
    retry_strategy: Box<dyn RetryStrategy>,
}

struct HeaderMapWrapper<'a>(pub &'a mut hyper::http::HeaderMap);

impl<'a> opentelemetry::propagation::Injector for HeaderMapWrapper<'a> {
    fn set(&mut self, key: &str, value: String) {
        if let Ok(k) = hyper::http::header::HeaderName::from_str(key)
            && let Ok(v) = hyper::http::header::HeaderValue::from_str(&value)
        {
            self.0.insert(k, v);
        }
    }
}

#[allow(clippy::upper_case_acronyms)]
#[derive(Clone, Debug)]
enum Inner {
    HTTP(
        hyper_util::client::legacy::Client<
            hyper_util::client::legacy::connect::HttpConnector,
            http_body_util::Full<hyper::body::Bytes>,
        >,
    ),
    #[cfg(feature = "use-rustls")]
    Rustls(
        hyper_util::client::legacy::Client<
            hyper_rustls::HttpsConnector<hyper_util::client::legacy::connect::HttpConnector>,
            http_body_util::Full<hyper::body::Bytes>,
        >,
    ),
    #[cfg(feature = "use-openssl")]
    OpenSSL(
        hyper_util::client::legacy::Client<
            hyper_openssl::client::legacy::HttpsConnector<
                hyper_util::client::legacy::connect::HttpConnector,
            >,
            http_body_util::Full<hyper::body::Bytes>,
        >,
    ),
}

impl Inner {
    fn request(
        &self,
        mut request: hyper::Request<http_body_util::Full<hyper::body::Bytes>>,
    ) -> hyper_util::client::legacy::ResponseFuture {
        opentelemetry::global::get_text_map_propagator(|propagator| {
            propagator.inject_context(
                &tracing::Span::current().context(),
                &mut HeaderMapWrapper(request.headers_mut()),
            )
        });
        match self {
            Inner::HTTP(client) => client.request(request),
            #[cfg(feature = "use-rustls")]
            Inner::Rustls(client) => client.request(request),
            #[cfg(feature = "use-openssl")]
            Inner::OpenSSL(client) => client.request(request),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct Builder {
    pool_idle_timeout: Option<std::time::Duration>,
    pool_max_idle_per_host: Option<usize>,
    connect_timeout: Option<std::time::Duration>,
    retry_strategy: Option<Box<dyn RetryStrategy>>,
}

impl Builder {
    pub fn set_pool_idle_timeout(&mut self, pool_idle_timeout: std::time::Duration) -> &mut Self {
        self.pool_idle_timeout = Some(pool_idle_timeout);
        self
    }

    pub fn pool_max_idle_per_host(&mut self, pool_max_idle_per_host: usize) -> &mut Self {
        self.pool_max_idle_per_host = Some(pool_max_idle_per_host);
        self
    }

    pub fn set_connect_timeout(&mut self, connect_timeout: std::time::Duration) -> &mut Self {
        self.connect_timeout = Some(connect_timeout);
        self
    }

    pub fn set_retry_strategy(&mut self, retry_strategy: Box<dyn RetryStrategy>) -> &mut Self {
        self.retry_strategy = Some(retry_strategy);
        self
    }

    #[allow(unused_variables)]
    pub fn build(&self, service_account_key: ServiceAccountKey) -> Result<Client, error::Error> {
        let mut connector = hyper_util::client::legacy::connect::HttpConnector::new();
        connector.set_connect_timeout(self.connect_timeout);
        let mut builder =
            hyper_util::client::legacy::Client::builder(hyper_util::rt::TokioExecutor::new());
        builder.pool_timer(hyper_util::rt::TokioTimer::new());
        if let Some(pool_idle_timeout) = self.pool_idle_timeout {
            builder.pool_idle_timeout(pool_idle_timeout);
        }
        if let Some(pool_max_idle_per_host) = self.pool_max_idle_per_host {
            builder.pool_max_idle_per_host(pool_max_idle_per_host);
        }
        let inner = Inner::HTTP(builder.build(connector));

        #[cfg(feature = "use-rustls")]
        let inner = {
            use hyper_rustls::ConfigBuilderExt;
            let mut http = hyper_util::client::legacy::connect::HttpConnector::new();
            http.set_connect_timeout(self.connect_timeout);
            http.enforce_http(false);
            let mut config = rustls::ClientConfig::builder_with_provider(std::sync::Arc::new(
                rustls::crypto::aws_lc_rs::default_provider(),
            ))
            .with_safe_default_protocol_versions()?
            .with_native_roots()?
            .with_no_client_auth();
            config.alpn_protocols = vec![b"h2".to_vec(), b"http/1.1".to_vec()];
            config.key_log = std::sync::Arc::new(rustls::KeyLogFile::new());
            let connector = hyper_rustls::HttpsConnector::from((http, config));
            let mut builder =
                hyper_util::client::legacy::Client::builder(hyper_util::rt::TokioExecutor::new());
            builder.pool_timer(hyper_util::rt::TokioTimer::new());
            if let Some(pool_idle_timeout) = self.pool_idle_timeout {
                builder.pool_idle_timeout(pool_idle_timeout);
            }
            if let Some(pool_max_idle_per_host) = self.pool_max_idle_per_host {
                builder.pool_max_idle_per_host(pool_max_idle_per_host);
            }
            Inner::Rustls(builder.build(connector))
        };

        #[cfg(feature = "use-openssl")]
        let inner = {
            use std::io::Write;
            let mut http = hyper_util::client::legacy::connect::HttpConnector::new();
            http.set_connect_timeout(self.connect_timeout);
            http.enforce_http(false);
            let mut connector = openssl::ssl::SslConnector::builder(openssl::ssl::SslMethod::tls())
                .context("error occurred while building openssl::ssl::SslConnector")?;
            connector
                .set_alpn_protos(b"\x02h2\x08http/1.1")
                .context("error occurred while configuring alpn protocols")?;
            connector.set_keylog_callback(|_, s| {
                if let Ok(path) = std::env::var("SSLKEYLOGFILE") {
                    if let Ok(mut file) = std::fs::OpenOptions::new()
                        .append(true)
                        .create(true)
                        .open(path)
                    {
                        let _ = writeln!(file, "{s}");
                    }
                }
            });
            let connector =
                hyper_openssl::client::legacy::HttpsConnector::with_connector(http, connector)
                    .context("error occurred while building hyper_openssl::HttpsConnector")?;
            let mut builder =
                hyper_util::client::legacy::Client::builder(hyper_util::rt::TokioExecutor::new());
            builder.pool_timer(hyper_util::rt::TokioTimer::new());
            if let Some(pool_idle_timeout) = self.pool_idle_timeout {
                builder.pool_idle_timeout(pool_idle_timeout);
            }
            if let Some(pool_max_idle_per_host) = self.pool_max_idle_per_host {
                builder.pool_max_idle_per_host(pool_max_idle_per_host);
            }
            Inner::OpenSSL(builder.build(connector))
        };

        if let Ok(host) = std::env::var("STORAGE_EMULATOR_HOST") {
            return Ok(Client {
                inner,
                service_account_key,
                token_cache: swr::Cache::new(),
                host: host.parse()?,
                without_authentication: true,
                retry_strategy: self.retry_strategy.clone().unwrap_or(Box::new(
                    strategy::JitteredExponentialBackoff::new(std::time::Duration::from_millis(10))
                        .take(3),
                )),
            });
        }

        Ok(Client {
            inner,
            service_account_key,
            token_cache: swr::Cache::new(),
            host: "https://www.googleapis.com".parse()?,
            without_authentication: false,
            retry_strategy: self.retry_strategy.clone().unwrap_or(Box::new(
                strategy::JitteredExponentialBackoff::new(std::time::Duration::from_millis(10))
                    .take(3),
            )),
        })
    }
}

impl Client {
    pub fn builder() -> Builder {
        Builder::default()
    }

    /// <https://datatracker.ietf.org/doc/html/rfc7523>
    #[cfg_attr(feature = "tracing", tracing::instrument(skip(self)))]
    #[cfg_attr(debug_assertions, elapsed)]
    async fn auth(&self, scope: Scope) -> Result<Token, error::Error> {
        let client = self.clone();
        let scope_clone = scope.clone();
        self.token_cache
            .get(&scope, move || async move {
                client.fetch_token(scope_clone).await
            })
            .await
            .map_err(|e| error::Error::from_message(e.to_string()))
    }

    #[cfg_attr(feature = "tracing", tracing::instrument(skip(self)))]
    async fn fetch_token(&self, scope: Scope) -> Result<swr::FetchResult<Token>, error::Error> {
        let header = jwt::Header {
            alg: jwt::Algorithm::RS256,
            jku: None,
            jwk: None,
            kid: None,
            x5u: None,
            x5c: None,
            x5t: None,
            x5t_s256: None,
            typ: Some("JWT".to_string()),
            cty: None,
            crit: None,
        };

        let now = std::time::SystemTime::now();
        let iat = now.duration_since(std::time::UNIX_EPOCH)?;
        let expire = now
            .add(std::time::Duration::from_secs(60))
            .duration_since(std::time::UNIX_EPOCH)?;

        let claims = Claims {
            base: jwt::Claims {
                iss: Some(self.service_account_key.client_email.clone()),
                sub: None,
                aud: Some(self.service_account_key.token_uri.clone()),
                exp: Some(format!("{}", expire.as_secs())),
                nbf: None,
                iat: Some(format!("{}", iat.as_secs())),
                jti: None,
            },
            scope: scope.as_ref().to_string(),
        };

        let private_key = rsa::RsaPrivateKey::from_pkcs8_pem(&self.service_account_key.private_key)
            .context("error occurred while generating rsa::RsaPrivateKey")?;
        let assertion = jwt::sign_with_rsa(&private_key, &header, &claims)
            .context("error occurred in jwt::sign_with_rsa")?;
        let body = serde_json::to_string(&AssertionBody {
            grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer".to_string(),
            assertion,
        })?;
        let request = hyper::Request::builder()
            .method(hyper::Method::POST)
            .uri(&self.service_account_key.token_uri)
            .header(hyper::header::CONTENT_TYPE, "application/json")
            .header(hyper::header::CONTENT_LENGTH, body.len())
            .body(http_body_util::Full::from(body))
            .context("error occurred while encoding a request body")?;
        let mut response = self.inner.request(request).await?;
        let response_body_bytes = response
            .body_mut()
            .collect()
            .await
            .map(http_body_util::Collected::to_bytes)
            .context("error occurred while encoding a response body")?;
        let token_response: TokenResponse = serde_json::from_slice(&response_body_bytes[..])?;
        let expires_in = token_response.expires_in;
        Ok(swr::FetchResult {
            value: Token::from(token_response),
            stale_after: std::time::Duration::from_secs(expires_in.saturating_sub(60)),
            expire_after: std::time::Duration::from_secs(expires_in.saturating_sub(30)),
        })
    }

    #[cfg_attr(feature = "tracing", tracing::instrument(skip(self)))]
    #[cfg_attr(debug_assertions, elapsed)]
    pub async fn download<S>(&self, bucket: S, object: S) -> Result<(Vec<u8>, i64), error::Error>
    where
        S: AsRef<str> + std::fmt::Debug + Sync,
    {
        let result: (hyper::body::Bytes, i64) =
            retry::spawn(self.retry_strategy.clone(), || async {
                hedged::spawn(std::time::Duration::from_millis(50), 1, || async {
                    let mut builder =
                        hyper::Request::builder()
                            .method(hyper::Method::GET)
                            .uri(format!(
                                "{}storage/v1/b/{}/o/{}?alt=media",
                                self.host,
                                percent_encoding::percent_encode(
                                    bucket.as_ref().as_bytes(),
                                    percent_encoding::NON_ALPHANUMERIC
                                ),
                                percent_encoding::percent_encode(
                                    object.as_ref().as_bytes(),
                                    percent_encoding::NON_ALPHANUMERIC
                                )
                            ));
                    if !self.without_authentication {
                        let token = self
                            .auth(Scope::ReadOnly)
                            .await
                            .context(
                                "error occurred while authenticating to GCS with Scope::ReadOnly",
                            )
                            .map_err(|e| retry::RetryError::from_unexpected_error(e.into()))?;
                        builder = builder.header(
                            hyper::header::AUTHORIZATION,
                            &format!("Bearer {}", token.access_token),
                        );
                    }
                    let request = builder
                        .body(http_body_util::Full::default())
                        .context("error occurred while encoding a request body")
                        .map_err(|e| retry::RetryError::from_unexpected_error(e.into()))?;
                    let mut response = match self.inner.request(request).await {
                        Ok(response) => response,
                        Err(e) => return handle_hyper_error(e),
                    };
                    let status = response.status();
                    let generation = response
                        .headers()
                        .get("x-goog-generation")
                        .and_then(|v| v.to_str().ok())
                        .and_then(|v| v.parse::<i64>().ok())
                        .unwrap_or(0);
                    let response_body_bytes = response
                        .body_mut()
                        .collect()
                        .await
                        .map(http_body_util::Collected::to_bytes)
                        .context("error occurred while encoding a response body")
                        .map_err(|e| retry::RetryError::from_unexpected_error(e.into()))?;
                    if !status.is_success() {
                        return handle_hyper_status_code(status, response_body_bytes);
                    }
                    Ok((response_body_bytes, generation))
                })
                .await
            })
            .await?;
        Ok((result.0.to_vec(), result.1))
    }

    #[cfg_attr(feature = "tracing", tracing::instrument(skip(self, content)))]
    #[cfg_attr(debug_assertions, elapsed)]
    pub async fn upload<S, T>(
        &self,
        bucket: S,
        object: S,
        content: T,
        generation: Option<i64>,
    ) -> Result<hyper::body::Bytes, error::Error>
    where
        S: AsRef<str> + std::fmt::Debug + Sync,
        T: AsRef<[u8]> + std::fmt::Debug + Sync,
    {
        let response_body_bytes: hyper::body::Bytes =
            retry::spawn(self.retry_strategy.clone(), || async {
                hedged::spawn(std::time::Duration::from_millis(50), 1, || async {
                    let mut uri = format!(
                        "{}storage/v1/b/{}/o?name={}&uploadType=media",
                        self.host,
                        percent_encoding::percent_encode(
                            bucket.as_ref().as_bytes(),
                            percent_encoding::NON_ALPHANUMERIC
                        ),
                        percent_encoding::percent_encode(
                            object.as_ref().as_bytes(),
                            percent_encoding::NON_ALPHANUMERIC
                        )
                    );
                    if let Some(g) = generation {
                        uri.push_str(&format!("&ifGenerationMatch={g}"));
                    }
                    let mut builder = hyper::Request::builder()
                        .method(hyper::Method::POST)
                        .uri(uri);
                    if !self.without_authentication {
                        let token = self
                            .auth(Scope::ReadWrite)
                            .await
                            .context(
                                "error occurred while authenticating to GCS with Scope::ReadWrite",
                            )
                            .map_err(|e| retry::RetryError::from_unexpected_error(e.into()))?;
                        builder = builder.header(
                            hyper::header::AUTHORIZATION,
                            &format!("Bearer {}", token.access_token),
                        )
                    }
                    let request = builder
                        .header(hyper::header::CONTENT_TYPE, "application/octet-stream")
                        .body(http_body_util::Full::from(content.as_ref().to_owned()))
                        .context("error occurred while encoding a request body")
                        .map_err(|e| retry::RetryError::from_unexpected_error(e.into()))?;
                    let mut response = match self.inner.request(request).await {
                        Ok(response) => response,
                        Err(e) => return handle_hyper_error(e),
                    };
                    let response_body_bytes = response
                        .body_mut()
                        .collect()
                        .await
                        .map(http_body_util::Collected::to_bytes)
                        .context("error occurred while encoding a response body")
                        .map_err(|e| retry::RetryError::from_unexpected_error(e.into()))?;
                    let status = response.status();
                    if !status.is_success() {
                        return handle_hyper_status_code(status, response_body_bytes);
                    }
                    Ok(response_body_bytes)
                })
                .await
            })
            .await?;
        Ok(response_body_bytes)
    }
}

fn handle_hyper_error<T>(error: hyper_util::client::legacy::Error) -> Result<T, retry::RetryError> {
    use error::context::ContextableError;
    let hyper_error =
        std::error::Error::source(&error).and_then(|e| e.downcast_ref::<hyper::Error>());
    // https://www.rfc-editor.org/rfc/rfc2616#section-8.1.4
    if hyper_error.is_some_and(hyper::Error::is_incomplete_message) {
        return Err(retry::RetryError::from_retriable_error(
            Box::new(error)
                .add_context("EOF error occurred while requesting to GCS")
                .into(),
        ));
    }
    // is_connect() cannot be determined to be retriable. https://github.com/hyperium/hyper/issues/1131#issuecomment-362379005
    if let Some(io_e) = hyper_error
        .and_then(std::error::Error::source)
        .and_then(|e| e.downcast_ref::<std::io::Error>())
    {
        // connect(2) may return ECONNREFUSED
        // https://elixir.bootlin.com/linux/v6.0.12/source/net/ipv4/tcp_output.c#L3869
        // tcp_reset may return ECONNREFUSED, EPIPE, ECONNRESET
        // https://elixir.bootlin.com/linux/v6.0.12/source/net/ipv4/tcp_input.c#L4311
        match io_e.kind() {
            std::io::ErrorKind::ConnectionRefused
            | std::io::ErrorKind::BrokenPipe
            | std::io::ErrorKind::ConnectionReset => {
                return Err(retry::RetryError::from_retriable_error(
                    error
                        .add_context("reset error occurred while requesting to GCS")
                        .into(),
                ));
            }
            std::io::ErrorKind::TimedOut => {
                return Err(retry::RetryError::from_retriable_error(
                    error
                        .add_context("timeout error occurred while requesting to GCS")
                        .into(),
                ));
            }
            _ => {}
        }
    }
    Err(retry::RetryError::from_unexpected_error(
        error
            .add_context("error occurred while requesting to GCS")
            .into(),
    ))
}

fn handle_hyper_status_code<T>(
    status_code: hyper::StatusCode,
    response_body_bytes: hyper::body::Bytes,
) -> Result<T, retry::RetryError> {
    match status_code {
        hyper::http::StatusCode::NOT_FOUND => Err(retry::RetryError::from_unexpected_error(
            Box::new(Error::NotFound),
        )),
        hyper::http::StatusCode::PRECONDITION_FAILED => Err(
            retry::RetryError::from_unexpected_error(Box::new(Error::PreconditionFailed)),
        ),
        hyper::http::StatusCode::CONFLICT
        | hyper::http::StatusCode::TOO_MANY_REQUESTS
        | hyper::http::StatusCode::BAD_GATEWAY
        | hyper::http::StatusCode::SERVICE_UNAVAILABLE
        | hyper::http::StatusCode::GATEWAY_TIMEOUT => Err(retry::RetryError::from_retriable_error(
            Box::new(Error::ServiceUnavailable),
        )),
        _ => Err(retry::RetryError::from_unexpected_error(Box::new(
            Error::InvalidStatusCode(
                status_code.into(),
                String::from_utf8_lossy(&response_body_bytes).to_string(),
            ),
        ))),
    }
}
