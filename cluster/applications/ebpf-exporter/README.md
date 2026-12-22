# ebpf-exporter

<!-- TOC -->
* [ebpf-exporter](#ebpf-exporter)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

ebpf-exporter is an [ebpf_exporter](https://github.com/cloudflare/ebpf_exporter) image bundling eBPF programs that export per-cgroup network metrics.

## Usage

`outbound` exports `ebpf_exporter_outbound_bytes_total`, the bytes of IP packets each cgroup's sockets send through non-loopback devices, labeled with the cgroup path as `cgroup`.
Only packets a socket of the host kernel sends are counted, so packets a node forwards for a pod are not counted again and pods under a virtual machine `runtimeClassName` (`kata-qemu`) are not counted at all, while traffic Istio intercepts is counted on the `istio-proxy` container, or on `ztunnel` for an ambient pod, rather than on the application container.
Encapsulated traffic (VXLAN, WireGuard) is counted once more on the cgroup of the process that created the tunnel device's socket.

The last element of a container's cgroup path carries its container ID, which joins with `kube_pod_container_info`, and with `kube_pod_init_container_info` for `istio-proxy`, a native sidecar:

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
