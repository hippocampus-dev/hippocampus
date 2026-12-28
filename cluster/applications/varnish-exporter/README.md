# varnish-exporter

<!-- TOC -->
* [varnish-exporter](#varnish-exporter)
  * [Requirements](#requirements)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

varnish-exporter is a Prometheus exporter that turns the counters `varnishstat` reports into metrics.

## Requirements

- `varnishstat` on `PATH`, from the same Varnish version as `varnishd`
- Read access to the `varnishd` working directory (`/var/lib/varnish`)

## Usage

```sh
$ varnish-exporter --address=0.0.0.0:9131
```

Counter names map to metrics as follows:

```
MAIN.n_lru_nuked        -> varnish_main_n_lru_nuked
SMA.s0.g_bytes          -> varnish_sma_g_bytes{ident="s0"}
VBE.boot1.default.fail  -> varnish_vbe_fail{ident="boot1.default"}
```

## Development

```sh
$ make dev
```
