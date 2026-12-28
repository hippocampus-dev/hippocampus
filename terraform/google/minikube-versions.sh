#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

# The versions files/usr/local/lib/minikube-worker/lib.sh reads from minikube for cluster/bin/join-worker.sh
kubernetes_version=$(minikube kubectl -- get node minikube -o jsonpath='{.status.nodeInfo.kubeletVersion}')
container_runtime_version=$(minikube kubectl -- get node minikube -o jsonpath='{.status.nodeInfo.containerRuntimeVersion}')
runc_version=$(minikube ssh -- runc --version | tr -d '\r' | awk 'NR == 1 {print $3}')
# A joining node pulls the images of every DaemonSet tolerating its remote-worker taint, read from their pods as well so the sidecars injected into them count, and from their templates so a DaemonSet with no node to run on yet still counts
daemonsets=$(minikube kubectl -- get daemonsets --all-namespaces -o json)
pods=$(minikube kubectl -- get pods --all-namespaces -o json)
# Every pod in the cluster exceeds the argument length --argjson would take it through
daemonset_images=$(jq -c --slurpfile pods <(printf '%s' "$pods") '
  [
    .items[]
    | select(any(.spec.template.spec.tolerations[]?; .operator == "Exists" and (.key // "") == "" and ((.effect // "") | IN("", "NoSchedule"))))
    | .metadata.uid as $uid
    | {
        accelerator: any(.spec.template.spec.affinity.nodeAffinity.requiredDuringSchedulingIgnoredDuringExecution.nodeSelectorTerms[]?.matchExpressions[]?; .key == "cloud.google.com/gke-accelerator"),
        images: [(.spec.template.spec, ($pods[0].items[] | select(any(.metadata.ownerReferences[]?; .uid == $uid)) | .spec)) | ((.initContainers // []) + .containers)[].image]
      }
  ]' <<< "$daemonsets")
images=$(jq -r '[.[] | select(.accelerator | not) | .images[]] | unique | join(" ")' <<< "$daemonset_images")
accelerator_images=$(jq -r '[.[].images[]] | unique | join(" ")' <<< "$daemonset_images")
jq -n --arg kubernetes_version "$kubernetes_version" --arg containerd_version "${container_runtime_version#containerd://}" --arg runc_version "$runc_version" --arg images "$images" --arg accelerator_images "$accelerator_images" '{$kubernetes_version, $containerd_version, $runc_version, $images, $accelerator_images}'
