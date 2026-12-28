# syntax=docker/dockerfile:1.4

FROM debian:bookworm-slim AS builder

RUN --mount=type=cache,target=/var/cache/apt/archives --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -y && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends clang libbpf-dev bpftool

WORKDIR /opt/builder

RUN bpftool btf dump file /sys/kernel/btf/vmlinux format c > /usr/include/vmlinux.h

COPY outbound.bpf.c /opt/builder/

RUN clang -g -O2 -target bpf -c outbound.bpf.c -o outbound.bpf.o

FROM ghcr.io/cloudflare/ebpf_exporter:v2.5.1
LABEL org.opencontainers.image.source="https://github.com/hippocampus-dev/hippocampus"
COPY --link --from=builder /opt/builder/outbound.bpf.o /etc/ebpf_exporter/outbound.bpf.o
COPY outbound.yaml /etc/ebpf_exporter/outbound.yaml
