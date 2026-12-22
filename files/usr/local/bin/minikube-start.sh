#!/usr/bin/env -S bash -l

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

readonly NETWORK_UUID=77e603d8-7747-451e-8391-13bb31022974
readonly POLL_SECONDS=5

if [ ! -f ~/.minikube/x86_64.iso ]; then
  d=$(mktemp -d --tmpdir=/var/tmp)
  trap 'sudo rm -rf "$d"' EXIT
  minikube_version=$(minikube version | awk 'NR == 1 {print $NF}')
  git clone https://github.com/kubernetes/minikube.git -b "$minikube_version" --single-branch --depth 1 "$d"
  cd "$d"

  # minikube < v1.37.0 defaults to 5.x kernel, apply kernel version patches
  if [ "$minikube_version" != "v1.37.0" ] && [ "$(printf '%s\n' "v1.37.0" "$minikube_version" | sort -V | awk 'NR==1')" = "$minikube_version" ]; then
    if [ "$MINIKUBE_KERNEL_VERSION" == "6.1" ]; then
      sed -ri 's/KERNEL_VERSION \?= (.+)/KERNEL_VERSION ?= 6.1.108/g' Makefile
      sed -ri 's/BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="(.+)"/BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="6.1.108"/g' deploy/iso/minikube-iso/configs/minikube_x86_64_defconfig
      sed -ri 's/BR2_PACKAGE_HOST_LINUX_HEADERS_CUSTOM_(.+)=y/BR2_PACKAGE_HOST_LINUX_HEADERS_CUSTOM_6_1=y/g' deploy/iso/minikube-iso/configs/minikube_x86_64_defconfig

      sed -ri 's|HYPERV_DAEMONS_SITE = https://www.kernel.org/pub/linux/kernel/v[0-9].x|HYPERV_DAEMONS_SITE = https://www.kernel.org/pub/linux/kernel/v6.x|g' deploy/iso/minikube-iso/arch/x86_64/package/hyperv-daemons/hyperv-daemons.mk
    elif [ "$MINIKUBE_KERNEL_VERSION" == "6.6" ]; then
      sed -ri 's/KERNEL_VERSION \?= (.+)/KERNEL_VERSION ?= 6.6.49/g' Makefile
      sed -ri 's/BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="(.+)"/BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="6.6.49"/g' deploy/iso/minikube-iso/configs/minikube_x86_64_defconfig
      sed -ri 's/BR2_PACKAGE_HOST_LINUX_HEADERS_CUSTOM_(.+)=y/BR2_PACKAGE_HOST_LINUX_HEADERS_CUSTOM_6_6=y/g' deploy/iso/minikube-iso/configs/minikube_x86_64_defconfig

      sed -ri 's|HYPERV_DAEMONS_SITE = https://www.kernel.org/pub/linux/kernel/v[0-9].x|HYPERV_DAEMONS_SITE = https://www.kernel.org/pub/linux/kernel/v6.x|g' deploy/iso/minikube-iso/arch/x86_64/package/hyperv-daemons/hyperv-daemons.mk

      # https://github.com/torvalds/linux/commit/82b0945ce2c2d636d5e893ad50210875c929f257
      sed -ri 's/hv_fcopy_daemon( \\\)?$/hv_fcopy_uio_daemon\1/g' deploy/iso/minikube-iso/arch/x86_64/package/hyperv-daemons/hyperv-daemons.mk
    else
      sed -ri 's/KERNEL_VERSION \?= (.+)/KERNEL_VERSION ?= 5.15.166/g' Makefile
      sed -ri 's/BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="(.+)"/BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="5.15.166"/g' deploy/iso/minikube-iso/configs/minikube_x86_64_defconfig
      sed -ri 's/BR2_PACKAGE_HOST_LINUX_HEADERS_CUSTOM_(.+)=y/BR2_PACKAGE_HOST_LINUX_HEADERS_CUSTOM_5_15=y/g' deploy/iso/minikube-iso/configs/minikube_x86_64_defconfig
    fi
  fi

  if [ -n "$MINIKUBE_CONTAINERD_VERSION" ]; then
    sed -ri "s/CONTAINERD_BIN_VERSION = .+/CONTAINERD_BIN_VERSION = ${MINIKUBE_CONTAINERD_VERSION}/g" \
      deploy/iso/minikube-iso/arch/x86_64/package/containerd-bin/containerd-bin.mk
  fi

  # https://github.com/torvalds/linux/blob/v6.10/kernel/trace/Kconfig#L766
  echo "CONFIG_FUNCTION_ERROR_INJECTION=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig
  echo "CONFIG_BPF_KPROBE_OVERRIDE=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig

  # https://github.com/torvalds/linux/blob/v6.6/kernel/trace/bpf_trace.c#L2504
  echo "CONFIG_FPROBE=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig
  # https://github.com/cilium/tetragon/blob/v1.6.1/pkg/bpf/detect_linux.go#L254-L273
  echo "CONFIG_SECURITYFS=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig

  echo "CONFIG_VIRTIO_BALLOON=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig
  echo "CONFIG_DAMON=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig
  echo "CONFIG_DAMON_PADDR=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig
  echo "CONFIG_DAMON_RECLAIM=y" >> deploy/iso/minikube-iso/board/minikube/x86_64/linux_x86_64_defconfig

  GOOS=linux GOARCH=amd64 go build -o out/auto-pause-amd64 cmd/auto-pause/auto-pause.go
  make buildroot-image
  make out/minikube-x86_64.iso
  mv out/minikube-amd64.iso ~/.minikube/x86_64.iso
fi

mkdir -p ~/.minikube/files/var/lib/kubelet
[ -f ~/.docker/config.json ] && cp ~/.docker/config.json ~/.minikube/files/var/lib/kubelet/config.json

mkdir -p ~/.minikube/files/etc/ssl/certs
if [ ! -f ~/.minikube/files/etc/ssl/certs/encryption.yaml ]; then
  cat <<EOS | sudo tee ~/.minikube/files/etc/ssl/certs/encryption.yaml > /dev/null
apiVersion: apiserver.config.k8s.io/v1
kind: EncryptionConfiguration
resources:
  - resources:
      - secrets
    providers:
      - secretbox:
          keys:
            - name: key
              secret: $(head -c 32 /dev/urandom | base64 -w0)
      - identity: {}
EOS
fi

if [ ! -f ~/.minikube/files/etc/ssl/certs/audit-policy.yaml ]; then
  cat <<EOS | sudo tee ~/.minikube/files/etc/ssl/certs/audit-policy.yaml > /dev/null
apiVersion: audit.k8s.io/v1
kind: Policy
rules:
  - level: Metadata
EOS
fi

if [ ! -f /var/lib/libvirt/network/mk-minikube.xml ]; then
  cat <<EOS | sudo tee /var/lib/libvirt/network/mk-minikube.xml > /dev/null
<network connections='1'>
  <name>mk-minikube</name>
  <uuid>${NETWORK_UUID}</uuid>
  <forward mode='nat'>
    <nat>
      <port start='1024' end='65535'/>
    </nat>
  </forward>
  <bridge name='virbr1' stp='on' delay='0'/>
  <mac address='52:54:00:21:3e:cb'/>
  <dns enable='no'/>
  <ip address='192.168.39.1' netmask='255.255.255.0'>
    <dhcp>
      <range start='192.168.39.2' end='192.168.39.253'/>
    </dhcp>
  </ip>
</network>
EOS
fi
# net-define rejects a same-name definition carrying a different UUID
# net-undefine alone leaves an active network running, which the define below still collides with
defined_network_uuid=$(sudo virsh net-uuid mk-minikube 2> /dev/null || true)
if [ -n "$defined_network_uuid" ] && [ "$defined_network_uuid" != "$NETWORK_UUID" ]; then
  sudo virsh net-destroy mk-minikube 2> /dev/null || true
  sudo virsh net-undefine mk-minikube
fi
sudo virsh net-define /var/lib/libvirt/network/mk-minikube.xml

# The kvm2 driver's domain template has no freePageReporting or discard (https://github.com/kubernetes/minikube/blob/v1.38.1/pkg/drivers/kvm/domain_definition_x86.go)
domain=$(sudo virsh dumpxml --inactive minikube 2> /dev/null || true)
if [ -n "$domain" ] && ! grep -q "freePageReporting='on'" <<< "$domain"; then
  printf '%s\n' "$domain" \
    | sed "s|<memballoon model='virtio'|<memballoon model='virtio' freePageReporting='on'|" \
    | sudo virsh define /dev/stdin
fi
domain=$(sudo virsh dumpxml --inactive minikube 2> /dev/null || true)
if [ -n "$domain" ] && ! grep -q "discard='unmap'" <<< "$domain"; then
  printf '%s\n' "$domain" \
    | sed "s|<driver name='qemu' type='raw' io='threads'|<driver name='qemu' type='raw' io='threads' discard='unmap'|" \
    | sudo virsh define /dev/stdin
fi

readonly RUNTIME_OPTION=(--kubernetes-version=v1.37.1 --container-runtime=containerd)
# NOTE: cluster/bin/join-worker.sh repeats the kubelet options and feature gates for workers, and files/usr/local/bin/minikube-worker.sh the shutdownGracePeriod
readonly CNI_OPTION=(--cni=false --force --extra-config=kubeadm.skip-phases=addon/kube-proxy)
readonly FEATURE_GATE_OPTION=(--feature-gates=HPAScaleToZero=true,MutatingAdmissionPolicy=true,ResourceHealthStatus=true,ReduceDefaultCrashLoopBackOffDecay=true,CRDObservedGenerationTracking=true,GenericWorkload=true,StatefulSetRecreateStrategy=true,InPlacePodVerticalScalingMemoryBackedVolumes=true,EmptyDirVolumeMode=true --extra-config=apiserver.runtime-config=admissionregistration.k8s.io/v1alpha1=true,admissionregistration.k8s.io/v1beta1=true,scheduling.k8s.io/v1beta1=true)
readonly AUDIT_OPTION=(--extra-config=apiserver.audit-policy-file=/etc/ssl/certs/audit-policy.yaml --extra-config=apiserver.audit-log-path=-)
# NOTE: A single node has nowhere to reschedule an evicted pod to, so an earlier threshold only buys the MemoryPressure taint that blocks BestEffort pods
# NOTE: Setting any eviction-hard signal zeroes kubelet's defaults for the rest, so nodefs and imagefs have to be restated here
readonly EVICTION_OPTION=("--extra-config=kubelet.eviction-soft='memory.available<100Mi'" "--extra-config=kubelet.eviction-soft-grace-period='memory.available=1m'" "--extra-config=kubelet.eviction-hard='memory.available<100Mi,nodefs.available<5%,imagefs.available<5%'")
# NOTE: These default to 300s, which swept every pod cluster-wide the last time kube-apiserver's liveness probe killed it
# NOTE: DefaultTolerationSeconds only fills in a key the pod does not already tolerate, so a pod that must outlast any outage declares its own toleration instead (cilium-etcd)
readonly TOLERATION_OPTION=(--extra-config=apiserver.default-not-ready-toleration-seconds=86400 --extra-config=apiserver.default-unreachable-toleration-seconds=86400)
readonly IMAGE_PULL_OPTION=(--extra-config=kubelet.serialize-image-pulls=false)
# NOTE: Pay attention to /proc/sys/kernel/pid_max when changing kubelet.max-pods
readonly RESOURCE_OPTION=(--extra-config=kubelet.max-pods=500 --cpus=16 --memory=64g --disk-size=300g --extra-config=kubelet.system-reserved=cpu=500m,memory=1Gi,ephemeral-storage=10Gi,pid=1000 --extra-config=kubelet.container-log-max-size=1Mi --extra-config=kubelet.container-log-max-files=2)
readonly ENCRYPTION_OPTION=(--extra-config=apiserver.encryption-provider-config=/etc/ssl/certs/encryption.yaml)
readonly APF_OPTIONS=(--extra-config=apiserver.max-mutating-requests-inflight=200 --extra-config=apiserver.max-requests-inflight=400)
readonly DISABLE_LEADER_ELECT_OPTION=(--extra-config=controller-manager.leader-elect=false --extra-config=scheduler.leader-elect=false)
readonly IMAGE_GC_OPTION=(--extra-config=kubelet.image-gc-high-threshold=80 --extra-config=kubelet.image-gc-low-threshold=70)
readonly POD_GC_OPTION=(--extra-config=controller-manager.terminated-pod-gc-threshold=100)
readonly SCRAPE_OPTION=(--extra-config=controller-manager.bind-address=0.0.0.0 --extra-config=scheduler.bind-address=0.0.0.0)
# NOTE: REGISTRY_ONLY sidecars blackhole the node IP OIDC discovery advertises
readonly SERVICE_ACCOUNT_OPTION=(--extra-config=apiserver.service-account-jwks-uri=https://kubernetes.default.svc.cluster.local/openid/v1/jwks)

readonly OPTION=(--vm-driver=kvm2 "${RUNTIME_OPTION[@]}" "${CNI_OPTION[@]}" "${FEATURE_GATE_OPTION[@]}" "${AUDIT_OPTION[@]}" "${EVICTION_OPTION[@]}" "${TOLERATION_OPTION[@]}" "${IMAGE_PULL_OPTION[@]}" "${RESOURCE_OPTION[@]}" "${ENCRYPTION_OPTION[@]}" "${APF_OPTIONS[@]}" "${DISABLE_LEADER_ELECT_OPTION[@]}" "${IMAGE_GC_OPTION[@]}" "${POD_GC_OPTION[@]}" "${SCRAPE_OPTION[@]}" "${SERVICE_ACCOUNT_OPTION[@]}" --extra-config=kubelet.housekeeping-interval=15s "--iso-url=file://${HOME}/.minikube/x86_64.iso")

mkdir -p ~/.minikube/machines
# A machine dir means a rawdisk is at stake; delete leaves only certs
machine_directories=$(find -L ~/.minikube/machines -mindepth 1 -maxdepth 1 -type d)
if [ "$(stat -c %i ~/.minikube/machines)" != "256" ] && [ -z "$machine_directories" ]; then
  [ -d ~/.minikube/machines.new ] || btrfs subvolume create ~/.minikube/machines.new
  find -L ~/.minikube/machines -mindepth 1 -maxdepth 1 -exec mv -t ~/.minikube/machines.new {} +
  rmdir ~/.minikube/machines
  mv ~/.minikube/machines.new ~/.minikube/machines
fi
# NOTE: Disable btrfs CoW so rawdisk inherits NoCow.
chattr +C ~/.minikube/machines

# https://github.com/kubernetes/minikube/blob/v1.38.1/pkg/minikube/kubeconfig/kubeconfig.go#L162-L165
kubectl config set-cluster minikube --certificate-authority ~/.minikube/ca.crt

started_at=$(date +%s)
# NOTE: TimeoutStartSec=1800 less 100s; the recovery path resets started_at
deadline=$((started_at + 1700))

trap 'minikube ssh -- "sudo systemctl stop kubelet && sudo systemctl stop containerd && sync" 2>/dev/null; exit 0' TERM

if ! TMPDIR=/var/tmp timeout --foreground 600 minikube start "${OPTION[@]}"; then
  if minikube ssh -- "sudo journalctl -u kubelet -u containerd -b --since=@${started_at} --no-pager | awk '/failed to (rename|mount|stat parent).*snapshot/{found=1} END{exit !found}'" 2>/dev/null; then
    minikube ssh -- "sudo systemctl stop kubelet && sudo systemctl stop containerd && sudo pkill -9 -f '[c]ontainerd-shim-runc-v2' && sudo rm -f /var/lib/containerd/io.containerd.metadata.v1.bolt/meta.db && sudo rm -rf /var/lib/containerd/io.containerd.snapshotter.v1.overlayfs/*"
    started_at=$(date +%s)
    TMPDIR=/var/tmp minikube start "${OPTION[@]}"
  else
    exit 1
  fi
fi

# minikube-worker.sh annotates each node of HYPERV_WORKERS only once it has joined
until wake_workers=$(minikube kubectl -- get nodes -o jsonpath='{range .items[?(@.metadata.annotations.wake-on-lan\.kaidotio\.github\.io/mac)]}{.metadata.name}{"\n"}{end}'); do
  sleep "$POLL_SECONDS"
done
for worker in ${wake_workers}; do
  /usr/local/bin/minikube-wake-worker.sh "$worker" || true
done

if minikube ssh -- "sudo journalctl -u kubelet -u containerd -b --since=@${started_at} --no-pager | grep -qE 'failed to (rename|mount|stat parent).*snapshot'" 2>/dev/null; then
  minikube ssh -- "sudo systemctl stop kubelet && sudo systemctl stop containerd && sudo pkill -9 -f '[c]ontainerd-shim-runc-v2' && sudo rm -f /var/lib/containerd/io.containerd.metadata.v1.bolt/meta.db && sudo rm -rf /var/lib/containerd/io.containerd.snapshotter.v1.overlayfs/*"
  minikube ssh -- "sudo systemctl start containerd"
  minikube ssh -- "sudo systemctl start kubelet"
fi

minikube ssh -- "sudo sed -i 's/^shutdownGracePeriod: .*/shutdownGracePeriod: 120s/' /var/lib/kubelet/config.yaml && sudo sed -i 's/^shutdownGracePeriodCriticalPods: .*/shutdownGracePeriodCriticalPods: 30s/' /var/lib/kubelet/config.yaml"

if minikube ssh -- "sudo grep -q '^maxParallelImagePulls:' /var/lib/kubelet/config.yaml" 2>/dev/null; then
  minikube ssh -- "sudo sed -i 's/^maxParallelImagePulls:.*/maxParallelImagePulls: 5/' /var/lib/kubelet/config.yaml"
else
  minikube ssh -- "echo 'maxParallelImagePulls: 5' | sudo tee -a /var/lib/kubelet/config.yaml > /dev/null"
fi

minikube ssh -- "sudo systemctl restart kubelet"

declare -A manifest_checksums sandboxes
for component in etcd kube-apiserver; do
  manifest_checksums[$component]=$(minikube ssh -- "sudo md5sum /etc/kubernetes/manifests/${component}.yaml" | tr -d '\r')
  until sandboxes[$component]=$(minikube ssh -- "sudo crictl pods --name ${component}-minikube --state ready -q" 2>/dev/null | tr -d '\r') && [ -n "${sandboxes[$component]}" ]; do
    sleep "$POLL_SECONDS"
  done
done

if minikube ssh -- "sudo grep -q 'listen-metrics-urls' /etc/kubernetes/manifests/etcd.yaml" 2>/dev/null; then
  minikube ssh -- "sudo sed -i 's/- --listen-metrics-urls=.*/- --listen-metrics-urls=http:\/\/0.0.0.0:2381/' /etc/kubernetes/manifests/etcd.yaml"
else
  minikube ssh -- "sudo sed -i '/- --data-dir=\/var\/lib\/minikube\/etcd/a\    - --listen-metrics-urls=http:\/\/0.0.0.0:2381' /etc/kubernetes/manifests/etcd.yaml"
fi
if minikube ssh -- "sudo grep -q 'quota-backend-bytes' /etc/kubernetes/manifests/etcd.yaml" 2>/dev/null; then
  minikube ssh -- "sudo sed -i 's/- --quota-backend-bytes=.*/- --quota-backend-bytes=8589934592/' /etc/kubernetes/manifests/etcd.yaml"
else
  minikube ssh -- "sudo sed -i '/- --data-dir=\/var\/lib\/minikube\/etcd/a\    - --quota-backend-bytes=8589934592' /etc/kubernetes/manifests/etcd.yaml"
fi
# NOTE: kubeadm requests 100m for etcd and 250m for kube-apiserver, below the 223m and 671m they peaked at while the node was saturated
minikube ssh -- "sudo sed -i 's/^\( *\)cpu: .*/\1cpu: 500m/' /etc/kubernetes/manifests/etcd.yaml"
minikube ssh -- "sudo sed -i 's/^\( *\)cpu: .*/\1cpu: 1000m/' /etc/kubernetes/manifests/kube-apiserver.yaml"
# NOTE: kubelet stopped the kube-apiserver whose manifest changed 10s after the edit, by when /readyz below had already answered from it
for component in etcd kube-apiserver; do
  manifest_checksum=$(minikube ssh -- "sudo md5sum /etc/kubernetes/manifests/${component}.yaml" | tr -d '\r')
  if [ "$manifest_checksum" != "${manifest_checksums[$component]}" ]; then
    until minikube ssh -- "sudo crictl pods --name ${component}-minikube --state ready -q | grep -vqx '${sandboxes[$component]}'" 2>/dev/null; do
      sleep "$POLL_SECONDS"
    done
  fi
done

# NOTE: The guest's page cache keeps free memory below the 20% wmarks_low default, under which DAMON_RECLAIM stays inactive (https://docs.kernel.org/admin-guide/mm/damon/reclaim.html#wmarks-low)
# NOTE: The guest has no swap to page anonymous memory out to
minikube ssh -- "if [ -d /sys/module/damon_reclaim ]; then echo 0 | sudo tee /sys/module/damon_reclaim/parameters/wmarks_low > /dev/null && echo Y | sudo tee /sys/module/damon_reclaim/parameters/skip_anon > /dev/null && echo Y | sudo tee /sys/module/damon_reclaim/parameters/enabled > /dev/null; fi"
# NOTE: Free page reporting returns only free blocks of pageblock size or larger (https://github.com/torvalds/linux/blob/v6.6/mm/page_reporting.c), and page cache dropped in the guest stayed fragmented below that under the default proactiveness of 20
minikube ssh -- "sudo sysctl -w vm.compaction_proactiveness=90 > /dev/null"

scope=$(systemctl list-units --type=scope --plain --no-legend 'machine-*minikube*' | awk 'NR == 1 {print $1}')
if [ -n "$scope" ]; then
  sudo systemctl edit --runtime --stdin minikube.service <<EOS
[Unit]
After=${scope}
EOS

  sudo systemctl set-property --runtime "$scope" MemorySwapMax=0
fi

until minikube kubectl -- get --raw /readyz > /dev/null 2>&1; do
  sleep "$POLL_SECONDS"
done

# cluster/manifests/local-path-provisioner/overlays/dev/patches/storage_class.yaml makes local-path the default StorageClass
if [ -n "$(minikube kubectl -- get storageclass local-path --ignore-not-found -o name)" ]; then
  minikube addons disable default-storageclass
fi

minikube kubectl -- wait --for=condition=Ready node/minikube --timeout="$((deadline - $(date +%s)))s"

# https://docs.cilium.io/en/stable/installation/taints/
minikube kubectl -- taint nodes minikube node.cilium.io/agent-not-ready=true:NoExecute --overwrite

if minikube kubectl -- get ValidatingAdmissionPolicy temporary.validating.kaidotio.github.io 2> /dev/null; then
  minikube kubectl -- delete ValidatingAdmissionPolicy temporary.validating.kaidotio.github.io
fi
if minikube kubectl -- get ValidatingAdmissionPolicyBinding temporary.validating.kaidotio.github.io 2> /dev/null; then
  minikube kubectl -- delete ValidatingAdmissionPolicyBinding temporary.validating.kaidotio.github.io
fi

# A restarted kube-controller-manager drops the in-memory retry backoff of the pod creations the policy denied (https://github.com/kubernetes/kubernetes/blob/v1.37.1/staging/src/k8s.io/client-go/util/workqueue/default_rate_limiters.go)
until sandboxes[kube-controller-manager]=$(minikube ssh -- "sudo crictl pods --name kube-controller-manager-minikube --state ready -q" 2>/dev/null | tr -d '\r') && [ -n "${sandboxes[kube-controller-manager]}" ]; do
  sleep "$POLL_SECONDS"
done
minikube ssh -- "sudo crictl --timeout=1m stopp ${sandboxes[kube-controller-manager]}"

code=0
remaining=$((deadline - $(date +%s)))
if [ "$remaining" -gt 0 ]; then
  timeout --foreground "$remaining" /usr/local/bin/hyperv-host.sh start || code=$?
fi

# A dispatcher that beat the pod-defaulting webhook keeps its emptyDir volume
if minikube kubectl -- get deployment kafka-controller -n knative-eventing > /dev/null 2>&1; then
  # kafka-webhook-eventing settles last
  # Both Deployments stay Available with no pod, since their maxUnavailable of 1 covers their single replica
  until [ "$(date +%s)" -ge "$deadline" ] || minikube kubectl -- wait --for=condition=Ready pod -l 'app in (kafka-controller,kafka-webhook-eventing)' -n knative-eventing --timeout="${POLL_SECONDS}s" 2> /dev/null; do sleep "$POLL_SECONDS"; done
  remaining=$((deadline - $(date +%s)))
  if [ "$remaining" -gt 0 ]; then
    for name in kafka-source-dispatcher kafka-broker-dispatcher kafka-channel-dispatcher; do
      empty=$(minikube kubectl -- get pod "${name}-0" -n knative-eventing -o jsonpath='{.spec.volumes[?(@.name=="contract-resources")].emptyDir}' 2> /dev/null || true)
      if [ -n "$empty" ]; then
        minikube kubectl -- delete pod "${name}-0" -n knative-eventing --wait=false 2> /dev/null || true
      fi
    done
  fi
fi

minikube ssh -- 'for directory in /var/lib/minikube/binaries/*/; do { [ -f "${directory}kubeadm.bak" ] || sudo cp "${directory}kubeadm" "${directory}kubeadm.bak"; } && sudo install -m 755 /usr/local/bin/kubeadm.sh "${directory}kubeadm"; done'

exit "$code"
