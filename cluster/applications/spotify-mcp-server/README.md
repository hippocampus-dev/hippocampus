# spotify-mcp-server

<!-- TOC -->
* [spotify-mcp-server](#spotify-mcp-server)
  * [Features](#features)
  * [Development](#development)
<!-- TOC -->

spotify-mcp-server is a Model Context Protocol server that provides Spotify track API access to AI agents.

## Features

- [x] OAuth 2.0 Protected Resource Metadata (RFC9728) on `/.well-known/oauth-protected-resource`
- [x] `401` with `WWW-Authenticate` on `/mcp` for a missing or rejected bearer token

## Development

```sh
$ make dev
```
