# tauri-releases

<!-- TOC -->
* [tauri-releases](#tauri-releases)
  * [Features](#features)
    * [Redirect URIs](#redirect-uris)
  * [Development](#development)
<!-- TOC -->

tauri-releases is a release distribution server that serves Tauri application update manifests.

## Features

- [x] Google sign-in on `/login`, limited to verified addresses listed in `ALLOWED_EMAILS`
- [x] DPoP-bound access tokens (RFC 9449) issued from `/token`
- [x] Sessions kept in the Redis at `REDIS_ADDRESS` (`host:port`)
- [x] `/.well-known/assetlinks.json` for taurim's App Link

### Redirect URIs

| `redirect_uri` | Caller | Accepted from |
|----------------|--------|---------------|
| `http://127.0.0.1:{port}` | taurin | Browsers whose User-Agent does not name Android |
| `https://{host}/taurim/callback` | taurim, through its App Link | Any browser |

## Development

```sh
$ make all
```
