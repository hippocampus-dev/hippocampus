# External Service

HTTP services exposed via Istio Gateway.

## When to Use

- Public APIs, web applications, dashboards
- Services requiring custom domain and TLS termination

## Example

MUST copy from: `cluster/manifests/bakery/`

## Files

| Directory | File | Purpose |
|-----------|------|---------|
| base/ | deployment.yaml | Pod template and replicas |
| base/ | service.yaml | ClusterIP service |
| base/ | horizontal_pod_autoscaler.yaml | CPU-based autoscaling |
| base/ | pod_disruption_budget.yaml | Availability during updates |
| overlays/dev/ | namespace.yaml | Namespace with pod-security labels |
| overlays/dev/ | network_policy.yaml | Ingress/egress rules |
| overlays/dev/ | peer_authentication.yaml | mTLS configuration |
| overlays/dev/ | sidecar.yaml | Istio egress rules |
| overlays/dev/ | telemetry.yaml | Tracing and metrics |
| overlays/dev/ | gateway.yaml | Istio Gateway for external access |
| overlays/dev/ | virtual_service.yaml | Routing rules |
| overlays/dev/patches/ | service.yaml | trafficDistribution: PreferClose |

### Gateway API Variant

Copy from: `cluster/manifests/tauri-releases/overlays/dev/`

| Directory | File | Purpose |
|-----------|------|---------|
| overlays/dev/ | gateway.yaml | Gateway API Gateway |
| overlays/dev/ | http_route.yaml | Gateway API routing rules |
| overlays/dev/ | istio_gateway.yaml | Istio Gateway on the shared ingress gateway |
| overlays/dev/ | virtual_service.yaml | Carries the host from the shared ingress gateway to the generated proxy |

istiod generates a proxy Deployment and Service of its own from every Gateway, and the only address reachable from outside the cluster is the shared `istio-ingressgateway`, so the Istio Gateway and VirtualService above stay in place to carry the host to that generated proxy.
Set `networking.istio.io/service-type: ClusterIP` on the Gateway, since the generated Service otherwise asks for a LoadBalancer address that stays pending and leaves the Gateway unprogrammed.
NetworkPolicy ingress for the workload selects the generated proxy by `gateway.networking.k8s.io/gateway-name: {gateway}` in the same namespace, and the proxy needs a policy of its own accepting `istio: ingressgateway` from `istio-gateways`.

## Host Configuration

Gateway and VirtualService must always define at least these two hosts:

| Host Pattern | Purpose | Required |
|--------------|---------|----------|
| `{service}.minikube.127.0.0.1.nip.io` | Local development (no OAuth2 authentication) | Always |
| `{service}.kaidotio.dev` | Production (OAuth2 authentication via ext-authz) | Always |
| `{service}-public.kaidotio.dev` | Public access without ext-authz | When needed |

`{service}.kaidotio.dev` must always be added to both the `istio-ingressgateway-ext-authz` and `istio-ingressgateway-oauth2-proxy` host lists in `cluster/manifests/istio-gateways/overlays/dev/patches/authorization_policy.yaml`.

### Domain Naming Convention

`-public` is an **additional** domain, not a replacement for the regular domain.
All external services have `{service}.kaidotio.dev` with ext-authz.
Services that also need unauthenticated access add `{service}-public.kaidotio.dev`:

| Condition | Hosts |
|-----------|-------|
| Default (ext-authz only) | `{service}.kaidotio.dev` |
| Needs public access (own auth, OAuth2 incompatible, etc.) | `{service}.kaidotio.dev` + `{service}-public.kaidotio.dev` |

When adding `-public`, also update Terraform as `## External Host (kaidotio.dev) Checklist` in `.claude/rules/cluster/manifests.md` decides from every path the host lets through:

| File | Change |
|------|--------|
| `terraform/cloudflare/access.tf` | Add a `cloudflare_zero_trust_access_application` bypassing `everyone` only when that checklist chooses one |
| `terraform/cloudflare/main.tf` | Add to `local.public_hosts` only when that checklist chooses it |

Document the reason for `-public` in the service's manifests directory.

## Key Modifications

- `kustomization.yaml`: Update image name and digest
- `deployment.yaml`: Update labels, container name, ports
- `service.yaml`: Update labels and ports
- `gateway.yaml`: Update hosts (both minikube and kaidotio.dev)
- `virtual_service.yaml`: Update hosts and destination
- `istio-gateways/.../authorization_policy.yaml`: Add or exclude kaidotio.dev host (see Host Configuration)
