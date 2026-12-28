# chrome-devtools-protocol-server

<!-- TOC -->
* [chrome-devtools-protocol-server](#chrome-devtools-protocol-server)
  * [Features](#features)
  * [Development](#development)
    * [E2E Testing](#e2e-testing)
<!-- TOC -->

chrome-devtools-protocol-server is a WebSocket server that proxies Chrome DevTools Protocol connections to headless Chrome instances.

## Features

| Port | Program | For |
|------|---------|-----|
| 59222 | socat | Callers reaching Chromium by IP address |
| 59223 | chrome-devtools-protocol-server | Callers reaching Chromium by name |

## Development

```sh
$ make all
```

### E2E Testing

```sh
$ make e2e
```
