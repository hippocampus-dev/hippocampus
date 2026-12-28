#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

kubectl get namespace istio-system > /dev/null 2>&1 || kubectl create namespace istio-system
kubectl label namespace/istio-system name=istio-system
kubectl label namespace/istio-system pod-security.kubernetes.io/enforce=privileged

kubectl get namespace istio-gateways > /dev/null 2>&1 || kubectl create namespace istio-gateways
kubectl label namespace/istio-gateways name=istio-gateways
kubectl label namespace/istio-gateways pod-security.kubernetes.io/enforce=baseline

curl -fsSL https://istio.io/downloadIstio | ISTIO_VERSION="${ISTIO_VERSION}" sh -

(
  cd "istio-${ISTIO_VERSION}"

  # istiod renders a Deployment from these templates for each waypoint and each Gateway of the istio class, and nothing else carries dnsConfig to it
  for template in manifests/charts/istio-control/istio-discovery/files/waypoint.yaml manifests/charts/istio-control/istio-discovery/files/kube-gateway.yaml; do
    sed -i '/^      serviceAccountName: {{.ServiceAccount | quote}}$/a\      dnsConfig:\n        options:\n        - name: ndots\n          value: "1"' "$template"
    grep -q 'name: ndots' "$template"
  done

  cat <<EOS | bin/istioctl install -y --manifests=manifests -f -
apiVersion: install.istio.io/v1alpha1
kind: IstioOperator
spec:
  hub: ghcr.io/hippocampus-dev/hippocampus/mirror/docker.io/istio
  values:
    cni:
      ambient:
        enabled: true
        # The runner pods log DNS through cilium-agent's DNS proxy (policy.cilium.io/l7-visibility in cluster/manifests/runner/overlays/dev/patches/runner.yaml)
        dnsCapture: false
        ipv6: false
      # On a joining node the kubernetes Service answers only once Cilium is up, and the agent waits 30s on its first list before it retries
      env:
        KUBERNETES_SERVICE_HOST: "$(minikube ip)"
        KUBERNETES_SERVICE_PORT: "8443"
    pilot:
      # istiod should not be horizontally scaled
      # https://github.com/istio/istio/issues/36763#issuecomment-1008512037
      autoscaleEnabled: false
      env:
        ENABLE_NATIVE_SIDECARS: "true"
        PILOT_ENABLE_IP_AUTOALLOCATE: "true"
        PILOT_ENABLE_AMBIENT: "true"
        CA_TRUSTED_NODE_ACCOUNTS: "istio-system/ztunnel,kube-system/ztunnel"
        PILOT_DEBOUNCE_AFTER: "300ms"
        PILOT_DEBOUNCE_MAX: "30s"
        # Adds this name to the SANs of the cert istiod serves on 15012, which ztunnel checks against the host its address below names
        ISTIOD_CUSTOM_HOST: istiod.istio-system.svc.cluster.local
      # Set here because IstioOperator KubernetesResourcesSpec lacks this field
      # https://github.com/istio/istio/issues/30719
      topologySpreadConstraints:
        - maxSkew: 1
          nodeAffinityPolicy: Honor
          nodeTaintsPolicy: Honor
          topologyKey: kubernetes.io/hostname
          whenUnsatisfiable: ScheduleAnyway
          matchLabelKeys:
            - pod-template-hash
          labelSelector:
            matchLabels:
              app: istiod
        - maxSkew: 1
          nodeAffinityPolicy: Honor
          nodeTaintsPolicy: Honor
          topologyKey: topology.kubernetes.io/zone
          whenUnsatisfiable: ScheduleAnyway
          matchLabelKeys:
            - pod-template-hash
          labelSelector:
            matchLabels:
              app: istiod
    global:
      # Same reason as values.ztunnel.caAddress, for the CA_ADDR every istio-agent dials; meshConfig.defaultConfig.discoveryAddress covers its XDS
      caAddress: istiod.istio-system.svc.cluster.local:15012
      logAsJson: true
      proxy:
        autoInject: disabled
        logLevel: error
        resources:
          requests:
            cpu: 10m
            memory: 128Mi
          limits:
            cpu: 100m
            memory: 128Mi
      waypoint:
        resources:
          requests:
            cpu: 10m
        topologySpreadConstraints:
          - maxSkew: 1
            nodeAffinityPolicy: Honor
            nodeTaintsPolicy: Honor
            topologyKey: kubernetes.io/hostname
            whenUnsatisfiable: ScheduleAnyway
            matchLabelKeys:
              - pod-template-hash
            labelSelector:
              matchExpressions:
                - key: gateway.networking.k8s.io/gateway-name
                  operator: Exists
          - maxSkew: 1
            nodeAffinityPolicy: Honor
            nodeTaintsPolicy: Honor
            topologyKey: topology.kubernetes.io/zone
            whenUnsatisfiable: ScheduleAnyway
            matchLabelKeys:
              - pod-template-hash
            labelSelector:
              matchExpressions:
                - key: gateway.networking.k8s.io/gateway-name
                  operator: Exists
    ztunnel:
      # The chart default istiod.istio-system.svc has one dot short of cluster.local, so ndots 1 sends it upstream as NXDOMAIN before the search list resolves it
      caAddress: istiod.istio-system.svc.cluster.local:15012
      xdsAddress: istiod.istio-system.svc.cluster.local:15012
      dnsConfig:
        options:
          - name: ndots
            value: "1"
    # https://istio.io/latest/docs/setup/additional-setup/gateway/#deploying-a-gateway
    gateways:
      istio-ingressgateway:
        injectionTemplate: gateway
      istio-egressgateway:
        injectionTemplate: gateway
  meshConfig:
    accessLogFile: /dev/null
    enableTracing: true
    defaultConfig:
      # Same reason as values.ztunnel.caAddress, for the XDS every istio-agent dials
      discoveryAddress: istiod.istio-system.svc.cluster.local:15012
      tracing: {}
      holdApplicationUntilProxyStarts: true
      # istio-agent and istio-cni read ISTIO_META_* from the istio-proxy container env rendered from here, which values.pilot.env never reaches
      proxyMetadata:
        EXIT_ON_ZERO_ACTIVE_CONNECTIONS: "true"
        ISTIO_META_DNS_CAPTURE: "true"
        ISTIO_META_ENABLE_HBONE: "true"
        ISTIO_META_ENABLE_SELF_DISCOVERY: "true"
      proxyHeaders:
        metadataExchangeHeaders:
          mode: IN_MESH
      # https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_stats
      proxyStatsMatcher:
        inclusionSuffixes:
          - outlier_detection.ejections_active
          - outlier_detection.ejections_enforced_total
          - outlier_detection.ejections_detected_consecutive_gateway_failure
          - outlier_detection.ejections_overflow
          - upstream_cx_connect_fail
          - upstream_cx_connect_timeout
          - upstream_rq_retry
          - upstream_rq_retry_success
    localityLbSetting:
      enabled: false
    zoneAwareLbSetting:
      enabled: true
    outboundTrafficPolicy:
      mode: REGISTRY_ONLY
    extensionProviders:
      - name: oauth2-proxy
        envoyExtAuthzHttp:
          service: oauth2-proxy.oauth2-proxy.svc.cluster.local
          port: "4180"
          includeRequestHeadersInCheck: ["cookie", "authorization"]
          includeAdditionalHeadersInCheck:
            "X-Auth-Request-Redirect": "%REQ(:SCHEME)%://%REQ(:AUTHORITY)%%REQ(:PATH)%"
          headersToUpstreamOnAllow: ["X-Auth-Request-User"]
          headersToDownstreamOnDeny: ["content-type", "set-cookie"]
      - name: otel-agent
        opentelemetry:
          service: otel-agent.otel.svc.cluster.local
          port: "4317"
      - name: prometheus
        prometheus: {}
      - name: envoy
        envoyFileAccessLog:
          path: /dev/stdout
          logFormat:
            labels:
              # http://ltsv.org/
              time: "%START_TIME%"
              host: "%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%"
              forwardedfor: "%REQ(X-FORWARDED-FOR)%"
              method: "%REQ(:METHOD)%"
              uri: "%REQ(:PATH)%"
              protocol: "%PROTOCOL%"
              status: "%RESPONSE_CODE%"
              size: "%BYTES_SENT%"
              reqsize: "%BYTES_RECEIVED%"
              referer: "%REQ(REFERER)%"
              ua: "%REQ(USER-AGENT)%"
              vhost: "%REQ(:AUTHORITY)%"
              reqtime: "%DURATION%"
              # Envoy specific fields
              respflag: "%RESPONSE_FLAGS%"
              # Additional fields
              scheme: "%REQ(:SCHEME)%"
              traceparent: "%REQ(TRACEPARENT)%"
              "x-client-ip": "%REQ(X-CLIENT-IP)%"
  components:
    base:
      enabled: true
    cni:
      enabled: true
    ztunnel:
      enabled: true
      k8s:
        resources:
          requests:
            cpu: 10m
            memory: 64Mi
          limits:
            cpu: 2000m
            memory: 1Gi
    pilot:
      enabled: true
      k8s:
        replicaCount: 2
        resources:
          limits:
            cpu: 2000m
            memory: 1Gi
          requests:
            cpu: 50m
            memory: 256Mi
        strategy:
          rollingUpdate:
            maxSurge: 25%
            maxUnavailable: 1
        overlays:
          - kind: Service
            name: istiod
            patches:
              - path: spec.trafficDistribution
                value: PreferClose
          - kind: Deployment
            name: istiod
            patches:
              - path: spec.template.spec.dnsConfig
                value:
                  options:
                    - name: ndots
                      value: "1"
    ingressGateways:
      - name: istio-ingressgateway
        namespace: istio-gateways
        enabled: true
        k8s:
          service:
            externalTrafficPolicy: Local
            ports:
              - port: 15021
                targetPort: 15021
                name: status-port
              - port: 80
                targetPort: 8080
                name: http2
              - port: 443
                targetPort: 8443
                name: https
          resources:
            limits:
              cpu: 2000m
              memory: 1Gi
            requests:
              cpu: 20m
              memory: 80Mi
          strategy:
            rollingUpdate:
              maxSurge: 25%
              maxUnavailable: 1
          hpaSpec:
            maxReplicas: 3
            minReplicas: 2
            metrics:
              - type: ContainerResource
                containerResource:
                  name: cpu
                  container: istio-proxy
                  target:
                    type: Utilization
                    averageUtilization: 80
          overlays:
            - kind: Deployment
              name: istio-ingressgateway
              patches:
                - path: spec.template.spec.dnsConfig
                  value:
                    options:
                      - name: ndots
                        value: "1"
                - path: spec.template.spec.containers.[name:istio-proxy].lifecycle
                  value: |
                    preStop:
                      exec:
                        command: ["sleep", "3"]
      - name: cluster-local-gateway
        namespace: istio-gateways
        enabled: true
        label:
          app: cluster-local-gateway
          istio: cluster-local-gateway
        k8s:
          service:
            ports:
              - port: 80
                targetPort: 8080
                name: http2
          resources:
            limits:
              cpu: 2000m
              memory: 1Gi
            requests:
              cpu: 20m
              memory: 80Mi
          strategy:
            rollingUpdate:
              maxSurge: 25%
              maxUnavailable: 1
          hpaSpec:
            maxReplicas: 3
            minReplicas: 2
            metrics:
              - type: ContainerResource
                containerResource:
                  name: cpu
                  container: istio-proxy
                  target:
                    type: Utilization
                    averageUtilization: 80
          overlays:
            - kind: Deployment
              name: cluster-local-gateway
              patches:
                - path: spec.template.spec.dnsConfig
                  value:
                    options:
                      - name: ndots
                        value: "1"
                - path: spec.template.spec.containers.[name:istio-proxy].lifecycle
                  value: |
                    preStop:
                      exec:
                        command: ["sleep", "3"]
    egressGateways:
      - name: istio-egressgateway
        namespace: istio-gateways
        enabled: true
        k8s:
          resources:
            limits:
              cpu: 2000m
              memory: 1Gi
            requests:
              cpu: 20m
              memory: 80Mi
          strategy:
            rollingUpdate:
              maxSurge: 25%
              maxUnavailable: 1
          hpaSpec:
            maxReplicas: 3
            minReplicas: 2
            metrics:
              - type: ContainerResource
                containerResource:
                  name: cpu
                  container: istio-proxy
                  target:
                    type: Utilization
                    averageUtilization: 80
          overlays:
            - kind: Deployment
              name: istio-egressgateway
              patches:
                - path: spec.template.spec.dnsConfig
                  value:
                    options:
                      - name: ndots
                        value: "1"
                - path: spec.template.spec.containers.[name:istio-proxy].lifecycle
                  value: |
                    preStop:
                      exec:
                        command: ["sleep", "3"]
EOS
)

rm -rf "istio-${ISTIO_VERSION}"
