# OpenTelemetry Environment Variables

The environment variables a container carries when it sends traces, all of them rather than a subset.

## Common (all languages)

| Variable | Value Pattern |
|----------|---------------|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://otel-agent.otel.svc.cluster.local:4317` |
| `OTEL_SERVICE_NAME` | Downward API: `metadata.labels['app.kubernetes.io/name']` |
| `OTEL_TRACES_SAMPLER` | `parentbased_traceidratio` |
| `OTEL_TRACES_SAMPLER_ARG` | `"1.0"` |
| `OTEL_BSP_SCHEDULE_DELAY` | `"5000"` |
| `OTEL_BSP_EXPORT_TIMEOUT` | `"30000"` |
| `OTEL_BSP_MAX_QUEUE_SIZE` | `"2048"` |
| `OTEL_BSP_MAX_EXPORT_BATCH_SIZE` | `"512"` |

## Go only (add after common variables)

| Variable | Value Pattern |
|----------|---------------|
| `OTEL_GO_X_EXEMPLAR` | `"true"` |
| `OTEL_METRICS_EXEMPLAR_FILTER` | `trace_based` |

## Example

Copy from: `cluster/manifests/reporting-server/overlays/dev/patches/deployment.yaml` (Go), `cluster/manifests/embedding-gateway/overlays/dev/patches/deployment.yaml` (Python)
