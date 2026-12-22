---
paths:
  - "**/destination_rule.yaml"
---

* Keep a `trafficPolicy.outlierDetection` (`consecutive5xxErrors: 0` where ejection is not wanted) in every DestinationRule whose policy or subset sets `localityLbSetting` with `failoverPriority` - Istio applies the priorities only when the cluster carries outlier detection (`enableFailover := l.Force || c.OutlierDetection != nil` in `LocalityLBSettings.ApplyToCluster` of `pilot/pkg/networking/core/loadbalancer/loadbalancer.go` in `istio.io/istio`), and a host-specific DestinationRule replaces rather than merges with the `*.svc.cluster.local` one in `cluster/manifests/istio-addons/base/destination_rule.yaml`, so the block reads as a no-op while dropping it passes `kustomize build` and sync and silently stops locality failover (`cluster/manifests/cortex-api/overlays/dev/destination_rule.yaml`)
