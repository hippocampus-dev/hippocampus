# redis-proxy

<!-- TOC -->
* [redis-proxy](#redis-proxy)
  * [Features](#features)
  * [Development](#development)
<!-- TOC -->

redis-proxy is a proxy for redis that supports read/write splitting and connection pooling.

## Features

- [x] Read routing to `--reader-remote-address` with `--reader-routing`
- [x] Write mirroring to `--mirror-remote-address`
- [x] Connection pooling over RESP2
- [ ] RESP3

## Development

```sh
$ make dev
```
