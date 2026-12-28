# prometheus-metrics-proxy-hook

<!-- TOC -->
* [prometheus-metrics-proxy-hook](#prometheus-metrics-proxy-hook)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

prometheus-metrics-proxy-hook is a Kubernetes admission webhook that injects a metrics proxy sidecar to ensure Prometheus scrapes complete before pod termination.

## Usage

See `examples/`.

## Development

```sh
$ make dev
```
