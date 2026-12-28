# tcp-proxy

<!-- TOC -->
* [tcp-proxy](#tcp-proxy)
  * [Features](#features)
  * [Development](#development)
<!-- TOC -->

tcp-proxy is a proxy for TCP workload that supports protocol-aware connection pooling.

## Features

- [x] `raw` mode without connection reuse
- [x] `http` mode with HTTP/1.1 connection pooling
- [x] `redis` mode with RESP2 connection pooling
- [ ] `redis` mode with RESP3

## Development

```sh
$ make dev
```
