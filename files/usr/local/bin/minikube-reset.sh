#!/usr/bin/env -S bash -l

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

minikube ssh -- "sudo systemctl restart kubelet"

until minikube kubectl -- get --raw /readyz > /dev/null 2>&1; do
  sleep 5
done

# The restarted kubelet can recreate the kube-apiserver sandbox (SandboxChanged) after /readyz has already passed, refusing connections for several seconds
until minikube kubectl -- wait --for=condition=Ready node/minikube --timeout=300s; do sleep 1; done

until minikube kubectl -- delete validatingwebhookconfiguration -l release!=istio; do sleep 5; done
until minikube kubectl -- get mutatingwebhookconfiguration -l release!=istio -o name \
  | awk '!/\/pods\.defaulting\.webhook\.kafka\.eventing\.knative\.dev$/ && !/\/relocatable-volume-controller$/' \
  | xargs -r minikube kubectl -- delete --ignore-not-found; do
  sleep 5
done

# kubectl delete and wait block on a pod of a node without a kubelet until the node returns
until ready_node_selector=$(minikube kubectl -- get nodes -o json | jq -r '[.items[] | select(.metadata.name != "minikube" and (any(.status.conditions[]; .type == "Ready" and .status == "True") | not)) | "spec.nodeName!=" + .metadata.name] | join(",")'); do sleep 5; done

until pods=$(minikube kubectl -- get pod -l app.kubernetes.io/name=cilium-agent -n kube-system --field-selector="$ready_node_selector" -o name); do sleep 5; done
if [ -n "$pods" ]; then
  until minikube kubectl -- delete pod -l app.kubernetes.io/name=cilium-agent -n kube-system --field-selector="$ready_node_selector"; do sleep 5; done
fi
until pods=$(minikube kubectl -- get pod -l k8s-app=istio-cni-node -n istio-system --field-selector="$ready_node_selector" -o name); do sleep 5; done
if [ -n "$pods" ]; then
  until minikube kubectl -- delete pod -l k8s-app=istio-cni-node -n istio-system --field-selector="$ready_node_selector"; do sleep 5; done
  until minikube kubectl -- wait --for=condition=Ready pod -l k8s-app=istio-cni-node -n istio-system --field-selector="$ready_node_selector" --timeout=10m; do sleep 1; done
fi
until pods=$(minikube kubectl -- get pod -l app=istiod -n istio-system --field-selector="$ready_node_selector" -o name); do sleep 5; done
if [ -n "$pods" ]; then
  until minikube kubectl -- delete pod -l app=istiod -n istio-system --field-selector="$ready_node_selector"; do sleep 5; done
  until minikube kubectl -- wait --for=condition=Ready pod -l app=istiod -n istio-system --field-selector="$ready_node_selector" --timeout=10m; do sleep 1; done
fi
until pods=$(minikube kubectl -- get pod -l app=ztunnel -n istio-system --field-selector="$ready_node_selector" -o name); do sleep 5; done
if [ -n "$pods" ]; then
  until minikube kubectl -- delete pod -l app=ztunnel -n istio-system --field-selector="$ready_node_selector"; do sleep 5; done
fi
until pods=$(minikube kubectl -- get pod -l operator.istio.io/component=IngressGateways -n istio-system --field-selector="$ready_node_selector" -o name); do sleep 5; done
if [ -n "$pods" ]; then
  until minikube kubectl -- delete pod -l operator.istio.io/component=IngressGateways -n istio-system --field-selector="$ready_node_selector"; do sleep 5; done
fi
until pods=$(minikube kubectl -- get pod -l operator.istio.io/component=EgressGateways -n istio-system --field-selector="$ready_node_selector" -o name); do sleep 5; done
if [ -n "$pods" ]; then
  until minikube kubectl -- delete pod -l operator.istio.io/component=EgressGateways -n istio-system --field-selector="$ready_node_selector"; do sleep 5; done
fi

# kubectl delete blocks on a StatefulSet pod recreated under a name that returned 404
until minikube kubectl -- delete pod --field-selector=metadata.namespace!=istio-system --all-namespaces --force --grace-period=0 --wait=false; do sleep 5; done
until minikube ssh -- sudo cat /etc/kubernetes/addons/storage-provisioner.yaml | minikube kubectl -- apply -f -; do sleep 5; done

# A restarted kube-controller-manager drops the retry backoff of the dispatcher pods pods.defaulting.webhook.kafka.eventing.knative.dev refused until its own pod was Ready (https://github.com/kubernetes/kubernetes/blob/v1.37.1/staging/src/k8s.io/client-go/util/workqueue/default_rate_limiters.go)
if minikube kubectl -- get deployment kafka-webhook-eventing -n knative-eventing > /dev/null 2>&1; then
  # The Deployment stays Available with no pod, since its maxUnavailable of 1 covers its single replica
  deadline=$(($(date +%s) + 600))
  until [ "$(date +%s)" -ge "$deadline" ] || { pods=$(minikube kubectl -- get pod -l app=kafka-webhook-eventing -n knative-eventing -o name) && [ -n "$pods" ]; }; do sleep 5; done
  remaining=$((deadline - $(date +%s)))
  if [ "$remaining" -gt 0 ] && minikube kubectl -- wait --for=condition=Ready pod -l app=kafka-webhook-eventing -n knative-eventing --timeout="${remaining}s"; then
    until sandbox=$(minikube ssh -- "sudo crictl pods --name kube-controller-manager-minikube --state ready -q" 2>/dev/null | tr -d '\r') && [ -n "$sandbox" ] && minikube ssh -- "sudo crictl --timeout=1m stopp $sandbox"; do sleep 5; done
  fi
fi
