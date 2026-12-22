# Go Runtime Sizing

How to wire `GOMAXPROCS`, `GOMEMLIMIT` and `GOGC` for a Go workload.

## Base and Overlay

In the workload's base manifest (`base/deployment.yaml`, `base/cron_job.yaml`), define ONLY the GOMAXPROCS/GOMEMLIMIT env vars (no resources section):

```yaml
env:
  - name: GOMAXPROCS
    valueFrom:
      resourceFieldRef:
        resource: limits.cpu
  - name: GOMEMLIMIT
    valueFrom:
      resourceFieldRef:
        resource: limits.memory
```

In the matching patch under `overlays/dev/patches/`, define ALL resources:

```yaml
containers:
  - name: {container-name}
    resources:
      requests:
        cpu: 10m
        memory: 64Mi
      limits:
        cpu: 1000m
        memory: 128Mi
```

The `resourceFieldRef` works at runtime (Kubernetes reads limits from the final merged manifest), not at Kustomize build time.
Patches merge into base before deployment.

## GOGC

Do NOT write `GOGC` to state the default.
`100` is the *Go runtime* default, not necessarily the application's — an application that calls `debug.SetGCPercent` or ships its own default reads the env var as an override, so writing `100` silently discards that tuning.
Scrape `go_gc_gogc_percent` from the running workload before writing any value — observed defaults in this cluster differ per application, so the number must come from the metric rather than from the Go documentation.

Set `GOGC` in `overlays/dev/patches/` only where measurement justifies lowering it.
The ceiling on what a lower `GOGC` reclaims is the drop in peak committed heap, computed against the value actually in effect — not against 100.
Only the resident part of that is returned, so check `go_memstats_heap_released_bytes` against `go_memstats_heap_sys_bytes`: a workload whose scavenger has already given the pages back has nothing left to reclaim.

## GOMAXPROCS

`GOMAXPROCS` is sourced with no `divisor`, and a divisor-less CPU `resourceFieldRef` rounds up to whole cores, so what the container sees is `ceil(limits.cpu)` and the value moves only when that ceiling changes.
`1000m` to `500m` leaves it at 1 while the CFS quota halves, but `1000m` to `1500m` moves it 1 to 2 and `2000m` to `1000m` moves it 2 to 1, so compare the two ceilings rather than looking for an integer between the endpoints.
Where the ceiling does move, the circularity clause in `.claude/reference/cluster/manifests/deriving-resource-values.md` governs instead, and it withholds the change altogether rather than merely redirecting where the number comes from.

## GOMEMLIMIT

Sourcing `GOMEMLIMIT` from `limits.memory` makes Go's soft limit equal the hard cgroup limit, so the transient overshoot Go permits above the soft limit lands on the OOM killer instead of triggering a GC.
Size `limits.memory` with headroom above the observed peak `container_memory_working_set_bytes`, not at it, and read sibling Go workloads' `requests`/`limits` for the prevailing spread rather than assuming a fixed ratio.
When the observed peak already sits against the current limit, the circularity clause in `.claude/reference/cluster/manifests/deriving-resource-values.md` governs instead, and it withholds the raise altogether rather than merely redirecting where the number comes from.

## Example

Copy from: `cluster/applications/gateway-proxy/manifests/deployment.yaml` (env), `cluster/manifests/gateway-proxy/overlays/dev/patches/deployment.yaml` (resources)
