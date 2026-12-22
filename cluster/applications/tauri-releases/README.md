# tauri-releases

<!-- TOC -->
* [tauri-releases](#tauri-releases)
  * [Features](#features)
    * [Redirect URIs](#redirect-uris)
  * [Development](#development)
<!-- TOC -->

tauri-releases is a release distribution server that serves Tauri application update manifests.

## Features

- [x] Google sign-in (OpenID Connect with PKCE) on `/login`, limited to verified addresses listed in `ALLOWED_EMAILS`
- [x] Authorization code bound to the JWK thumbprint the caller passes to `/login` as `dpop_jkt` (RFC 9449 Section 10), handed back to the caller's `redirect_uri` as `code` with its `state`, only after the user presses the button on a page `/login` shows, whose form must be posted from the same origin, as `### Redirect URIs` lists
- [x] Token endpoint `/token` exchanging that code within 60 seconds, once, for a DPoP-bound access token (`grant_type=authorization_code` with the `redirect_uri` given to `/login`, and a `DPoP` proof signed by the key the code is bound to)
- [x] Sessions, including the authorization codes and access tokens handed to applications, kept for up to 400 days in the Redis at `REDIS_ADDRESS` (`host:port`), which also records the used authorization codes and DPoP proofs so that every replica rejects their reuse, every endpoint but `/taurim/callback`, `/.well-known/assetlinks.json` and `/healthz` answering 503 while it is unreachable
- [x] `/.well-known/assetlinks.json` served without sign-in so Android can verify taurim's App Link
- [x] DPoP-bound access token required on every request outside `/login`, `/token`, `/callback`, `/taurim/callback`, `/.well-known/assetlinks.json` and `/healthz`, as `Authorization: DPoP` with a `DPoP` proof (RFC 9449, ES256), each proof accepted once and only within 5 minutes of its `iat`, and a 401 carrying a `WWW-Authenticate: DPoP` challenge otherwise

### Redirect URIs

| `redirect_uri` | Caller | Accepted from |
|----------------|--------|---------------|
| `http://127.0.0.1:{port}` | taurin | Browsers whose User-Agent does not name Android |
| `https://{host}/taurim/callback` | taurim, through its App Link | Any browser |

## Development

```sh
$ make all
```
