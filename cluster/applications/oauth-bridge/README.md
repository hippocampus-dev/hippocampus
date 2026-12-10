# oauth-bridge

<!-- TOC -->
* [oauth-bridge](#oauth-bridge)
  * [Features](#features)
  * [Requirements](#requirements)
  * [Development](#development)
<!-- TOC -->

oauth-bridge is an HTTP service that proxies OAuth 2.0 authorization code and device code flows for multiple providers, storing encrypted tokens in Redis.

## Features

- [x] Google OAuth 2.0 (authorization code, token refresh)
- [x] oauth2-proxy (session cookie as the access token)
- [x] Slack OAuth 2.0 (authorization code)
- [x] Spotify OAuth 2.0 (authorization code, token refresh)
- [x] Downstream PKCE (S256) on `/authorize` and `/token`
- [x] Token refresh on `/token` answered with `invalid_grant` when the provider rejects the refresh token or offers no refresh, and with 503 when the provider cannot be reached or fails otherwise
- [x] Redirect URI restricted on `/authorize` to loopback HTTP or an HTTPS URI listed in `--redirect-uri`, matched exactly
- [x] Device flow verification page with a `user_code`
- [x] Upstream PKCE (S256): a verifier is issued per request and each provider chooses whether to use it
- [x] Token revocation on `/revoke`: relayed upstream for Google and Slack, answered with `unsupported_token_type` for oauth2-proxy, and not offered for Spotify

## Requirements

- oauth2-proxy provider: `PROVIDER_URL` must point at the upstream oauth2-proxy
- oauth2-proxy provider: `CALLBACK_URL` must be a host that the upstream oauth2-proxy covers with both `--cookie-domain`, so that the session cookie reaches `/callback`, and `--whitelist-domain`, so that `rd` is accepted
- Device flow: the per-client `user_code` attempt limit holds only for requests to `/device` that arrive through Cloudflare; other requests are keyed on `X-Forwarded-For` or `X-Client-IP` as the client sent them

## Development

```sh
$ export CLIENT_ID=<oauth-client-id>
$ export CLIENT_SECRET=<oauth-client-secret>
$ export CALLBACK_URL=<https://oauth-bridge.example.com/callback>
$ export BASE_URL=<https://oauth-bridge.example.com>
$ make dev
```
