# ebpf-exporter

<!-- TOC -->
* [ebpf-exporter](#ebpf-exporter)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

ebpf-exporter is an [ebpf_exporter](https://github.com/cloudflare/ebpf_exporter) image bundling eBPF programs that export per-cgroup network metrics.

## Usage

`outbound` exports `ebpf_exporter_outbound_bytes_total`, the bytes each cgroup's sockets send through non-loopback devices, labeled with the cgroup path as `cgroup`.
Traffic Istio intercepts is counted on `istio-proxy` (or `ztunnel` for an ambient pod), pods with `runtimeClassName: kata-qemu` are not counted, and VXLAN or WireGuard traffic is counted again on the tunnel's owner.

Join it with `kube_pod_container_info` and `kube_pod_init_container_info` by container ID:

```promql
sum by (namespace, pod, container) (
  label_replace(rate(ebpf_exporter_outbound_bytes_total[5m]), "container_id", "containerd://$1", "cgroup", ".*[/-]([0-9a-f]{64})(\\.scope)?")
  * on (container_id) group_left(namespace, pod, container) {__name__=~"kube_pod_container_info|kube_pod_init_container_info", container_id!=""}
)
```

## Development

```sh
$ make all
```
