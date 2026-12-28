# tls-intercept-proxy

<!-- TOC -->
* [tls-intercept-proxy](#tls-intercept-proxy)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

tls-intercept-proxy is a forward proxy that terminates TLS with certificates issued on the fly so that a plain HTTP backend can handle requests a client sends over HTTPS before they reach the original host.

## Usage

The remote address must send requests on to the reverse proxy with `X-Original-Scheme` and `X-Original-Host` kept.

```
client
  │ CONNECT example.com:443, then TLS answered with a certificate issued for example.com
  ▼
forward proxy :3128
  │ http://remote-address/, Host: remote-host
  │ X-Original-Scheme: https, X-Original-Host: example.com
  ▼
remote address (remote-address)
  │ forwarded on with both headers still on the request
  ▼
reverse proxy :8080
  │ https://example.com/, Host: example.com, both headers removed
  ▼
example.com
```

```sh
$ tls-intercept-proxy \
    --local-forward-proxy-address=0.0.0.0:3128 \
    --local-reverse-proxy-address=0.0.0.0:8080 \
    --remote-address=varnish:6081 \
    --remote-host=varnish \
    --certificate-authority-file=/var/certs/tls.crt \
    --certificate-authority-private-key-file=/var/certs/tls.key
```

Clients must trust the certificate authority.
Chromium accepts it through `--ignore-certificate-errors-spki-list=<base64 encoded SHA-256 of the certificate authority SubjectPublicKeyInfo>`.

## Development

```sh
$ export CERTIFICATE_AUTHORITY_FILE=<path>
$ export CERTIFICATE_AUTHORITY_PRIVATE_KEY_FILE=<path>
$ make dev
```
