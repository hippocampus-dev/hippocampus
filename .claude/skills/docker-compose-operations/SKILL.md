---
name: docker-compose-operations
description: Operations for local container stacks defined in docker-compose.yaml or docker-compose/ directory. Handles AI/ML services (Ollama, ComfyUI), standalone databases, and local observability stacks. Use for 'docker compose' commands, checking container logs, restarting specific local services, or reading the traces an application run on the host with `make dev` sends to the local Tempo. For cluster Grafana/Prometheus (via kubectl or cluster/manifests/), use kubernetes-operations instead.
context: fork
keywords: docker-compose, compose, container, local-dev, ollama, strata, comfyui, stable-diffusion, mcp-server, container-logs, envoy-local, tempo, コンテナ, ローカル環境
---

* Access services via `*.127.0.0.1.nip.io` domains through Envoy gateway
* GPU services require `runtime: nvidia` (NVIDIA Docker runtime)
* Use `docker compose logs -f <service>` for real-time log monitoring
* Inside the claudex sandbox every `docker` subcommand reaches the rootless daemon, which holds none of this stack - take the route in `### Reaching the Stack from the claudex Sandbox` instead

## Service Categories

| Category | Services | Access |
|----------|----------|--------|
| AI/ML (profile) | comfyui, stable-diffusion-*, llama.cpp, yue, strata | Profile-based |
| AI/ML (always-on) | ollama, open-webui, autocomfy | Always-on |
| Web | pianify | Always-on |
| Observability | grafana, prometheus, tempo, loki, opentelemetry-collector, pyroscope | Always-on |
| Datastores | mysql, redis, minio, qdrant, cassandra, influxdb | Always-on |
| Gateway | envoy, mitmproxy | Always-on |
| MCP Servers | github-mcp-server, playwright-mcp, chrome-devtools-mcp, mcp-filesystem | Always-on |

### Available Profiles

| Profile | Description | GPU |
|---------|-------------|-----|
| stable-diffusion-webui | Original Stable Diffusion WebUI, sent to the WSL distribution on hyperv-host by `setup-hyperv-host-wsl.sh` rather than run on this host, and started there by hand | Yes |
| stable-diffusion-webui-forge | Improved Stable Diffusion WebUI | Yes |
| comfyui | Node-based AI image generation, run in the WSL distribution on hyperv-host by `setup-hyperv-host-wsl.sh` rather than on this host | Yes |
| llama.cpp | LLaMA.cpp for LLM inference | Yes |
| yue | Yue server | Yes |
| strata | Strata for LLM inference over OpenAI- and Anthropic-compatible APIs, serving MoE models whose smallest Ollama build does not fit this host (now Qwen3.8-Flash-Next), and pinning about 43 GB of RAM with the default `STRATA_MODEL` while it runs, so start it only when needed | Yes |

## Common Commands

```bash
# Start profile-based services
docker compose --profile=comfyui up -d

# View logs
docker compose logs -f grafana

# Execute commands in container
docker compose exec redis redis-cli
docker compose exec mysql mysql -u hippocampus -p

# Check GPU status
docker compose exec dcgm-exporter nvidia-smi

# Restart service
docker compose restart prometheus
```

## Web Interfaces

Services are accessible via `http://{service}.127.0.0.1.nip.io`.
See `docker-compose/envoy/envoy.yaml` for available domains.

| Service | URL | Note |
|---------|-----|------|
| Envoy Admin | `http://localhost:9901` | Direct access |
| ttyd, Guacamole | `https://ttyd.kaidotio.dev`, `https://guacamole.kaidotio.dev/guacamole/` | Envoy answers their `127.0.0.1.nip.io` hosts with 401 unless a Cloudflare Access JWT arrives in `Cf-Access-Jwt-Assertion`; through the Cloudflare Tunnel they also ask for a GitHub login through oauth2-proxy |
| mitmproxy Web | `http://localhost:18081` | Open the `?token=` URL mitmweb prints on each start in `journalctl -u hippocampus-compose.service` |

## Debugging Workflow

1. **Check service status**: `docker compose ps`
2. **View logs**: `docker compose logs -f <service>`
3. **Check health**: `docker compose exec <service> healthcheck-command`
4. **Inspect network**: `docker compose exec envoy curl -s http://<service>:<port>/health`

| Symptom | Action |
|---------|--------|
| Service not starting | Check logs, verify dependencies, check volumes |
| Connection refused | Verify network, check service health |
| GPU not available | Check `nvidia-smi`, verify runtime configuration |
| Model download failed | Check `HF_HUB_TOKEN`, verify network access |

### Reaching the Stack from the claudex Sandbox

| Need | Route |
|------|-------|
| Logs | `journalctl -u hippocampus-compose.service` |
| Web UI, HTTP API | `http://{service}.127.0.0.1.nip.io` |
| Datastore query, health endpoint | The port the service publishes on `127.0.0.1` - `redis-cli`, `mysql` and `mc` are absent, so drive it with `curl` or `python3` |
| GPU state | `nvidia-smi` directly, not `docker compose exec dcgm-exporter nvidia-smi` |
| Service status, `exec`, `up`/`down`/`restart`, volume contents | Ask the user to run that `docker compose` subcommand on the host |
| comfyui logs, status, restart | Ask the user to run `journalctl` or `systemctl` for `hippocampus-compose.service` over `ssh -p 2222 root@hyperv-host.local`, and `setup-hyperv-host-wsl.sh` after changing its compose definition |
| stable-diffusion-webui start, logs, stop | Ask the user to run `docker compose` in `/opt/hippocampus` over `ssh -p 2222 root@hyperv-host.local` with the `-f` files the `ExecStart` of that `hippocampus-compose.service` lists, naming `stable-diffusion-webui stable-diffusion-webui-downloader` as that `ExecStart` names its own services, and to stop it before `hyperv-host.sh off` or `stop`, which leave it running |

Every service's output except stable-diffusion-webui and comfyui reaches the journal of `hippocampus-compose.service`.

```bash
journalctl -u hippocampus-compose.service -f
journalctl -u hippocampus-compose.service --no-pager -o cat | grep '^autocomfy-1 '
```

Each line keeps the `<service>-1  |` prefix `docker compose up` writes, so `grep` selects one service the way `docker compose logs <service>` would.

### Reading Traces

An application run on the host that sets `OTEL_EXPORTER_OTLP_ENDPOINT=https://opentelemetry-collector.127.0.0.1.nip.io`, such as through its `.env` under `make dev`, sends its traces to this stack's Tempo, read through `http://grafana.127.0.0.1.nip.io` rather than the minikube Grafana.

```bash
GRAFANA=http://grafana.127.0.0.1.nip.io
TEMPO="$GRAFANA/api/datasources/proxy/uid/$(curl -sS $GRAFANA/api/datasources/name/Tempo | python3 -c 'import json,sys;print(json.load(sys.stdin)["uid"])')"
curl -sS -G "$TEMPO/api/search" --data-urlencode 'q={resource.service.name="<OTEL_SERVICE_NAME>"}' --data-urlencode "start=$(date -d '1 hour ago' +%s)" --data-urlencode "end=$(date +%s)"
curl -sS "$TEMPO/api/traces/<traceID>" | python3 -c 'import json,sys;[print(p["name"],(int(p["endTimeUnixNano"])-int(p["startTimeUnixNano"]))/1e9) for b in json.load(sys.stdin)["batches"] for s in b["scopeSpans"] for p in s["spans"]]'
```

## Volume Management

```bash
# List volumes
docker volume ls | grep hippocampus

# Inspect volume
docker volume inspect hippocampus_comfyui-models

# Access volume data via ephemeral-container
docker compose exec ephemeral-container ls /home/nonroot/ComfyUI/models
```

## Reference

If managing AI/ML services:
  See [AI/ML Services](reference/ai-ml.md)
