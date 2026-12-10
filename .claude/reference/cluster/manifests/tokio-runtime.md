# Rust (tokio) Runtime Sizing

How `resources.limits.cpu` decides the worker thread count of a tokio workload.

## CPU Quota

Set `resources.limits.cpu` to enable cgroup-based detection via `available_parallelism()`, which reads the CFS quota:

```yaml
resources:
  requests:
    cpu: 5m
  limits:
    cpu: 1000m
```

`requests.cpu` sets the cgroup weight and leaves the quota unset, so a container carrying a request alone detects the node's full core count.
`available_parallelism()` rounds that quota down and clamps it at one, so the `1000m` above yields a single worker thread and `2000m` two — the opposite direction from the Downward API's `ceil()` in `## GOMAXPROCS` of `.claude/reference/cluster/manifests/go-runtime.md`.
Before introducing a quota on a workload that has none, see `## When to Define Resources` in `.claude/rules/cluster/manifests.md`.
