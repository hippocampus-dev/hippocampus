---
paths:
  - "cluster/applications/*/api/**/*_types.go"
---

* Mark `+kubebuilder:validation:XValidation:rule="self == oldSelf"` on every spec field a finalizer's cleanup reads to locate the external object it removes (`cluster/applications/ruler-manifest-controller/api/v1/ruleset_types.go`'s `rulerServiceRef`, `cluster/applications/github-actions-runner-controller/api/v1/scaleset_types.go`'s `runnerGroup`) - the cleanup resolves its target from the spec as it stands at deletion and nothing records the target an earlier reconcile wrote to, so an edit moves the eventual delete to the new target and leaves the object on the old one behind while the finalizer comes off without error; for an optional field, also mark `has(self.{field}) == has(oldSelf.{field})` on the enclosing struct (`ScaleSetSpec` in the same `scaleset_types.go`), since a transition rule on an optional field does not apply to updates that set or unset it (https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/#transition-rules)
