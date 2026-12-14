---
paths:
  - "cluster/bin/deploy-istio.sh"
---

* Reach for `proxyStatsMatcher.inclusionSuffixes` rather than `inclusionRegexps` wherever a tail match suffices - Envoy compiles `safe_regex` to a full-string match, so a pattern written for partial matching selects nothing while `istioctl install` and proxy startup both succeed, whereas a suffix is anchored by construction
* Set a field through the IstioOperator `values` wherever the chart exposes it (`values.global.waypoint`), and `sed` a template under `manifests/charts/` only for what no value carries (the `ndots` `dnsConfig`) - template lines move between releases and `sed` exits 0 when nothing matches, so the patch silently stops applying, as the waypoint `cpu: 100m` edit did at 1.24
* Take the re-defaults that the `99_mirror-*` bullet "A `99_mirror-*` tag bump deploys nothing on its own" in `.claude/rules/.github/workflows.md` asks to check from the new release's `manifests/helm-profiles/compatibility-version-<previous minor>.yaml` when `ISTIO_VERSION` moves - it lists every value the release re-defaulted, while the release notes leave some out
