#!/usr/bin/env -S bash -l

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

readonly FIREWALL_TAG=minikube-gce-worker
readonly INSTANCE_GROUP=minikube-gce-worker
readonly ZONE=asia-northeast1-a
readonly INTERFACE=wg-gce
# GCE's 1460-byte MTU less WireGuard's 60-byte IPv4 overhead
# cluster/bin/deploy-cilium.sh gives Cilium the same MTU
readonly MTU=1400
# https://cloud.google.com/compute/docs/instances/spot#preemption-process
readonly SHUTDOWN_GRACE_PERIOD=30s
readonly SHUTDOWN_GRACE_PERIOD_CRITICAL_PODS=15s
# GCE reports RUNNING before the guest accepts SSH
readonly BOOT_SECONDS=180
readonly CACHE_DISK_SIZE_GB=100

usage() {
  cat <<EOS
Usage:
   minikube-gce-worker.sh

Peer, route and admit every running instance of the minikube-gce-worker and minikube-gce-worker-gpu* instance groups over WireGuard, joining the ones that are not a node yet over IAP SSH with cluster/bin/join-worker.sh
Delete the node of every instance that is gone or was recreated after the node joined
Give each GPU instance a disk of its group for the FS-Cache and the container images that no other instance holds, creating one when none is free, which terraform/google/minikube-gce-worker-cache-cleanup.sh deletes once it has been detached for a day
EOS
}

args=()
while (( $# )); do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    -*|--*)
      echo "Unsupported flag $1" 1>&2
      exit 1
      ;;
    *)
      args+=("$1")
      shift
      ;;
  esac
done

if [ "${#args[@]}" -ne 0 ]; then
  usage 1>&2
  exit 1
fi

source /usr/local/lib/minikube-worker/lib.sh

project=$(gcloud config get-value project)
if [ -z "$project" ]; then
  exit 0
fi
instances=$(retry gcloud compute instances list --zones "$ZONE" --filter "name ~ ^${INSTANCE_GROUP}-" --format 'value(name,status,networkInterfaces[0].networkIP,networkInterfaces[0].accessConfigs[0].natIP,creationTimestamp.date("%s"),lastStartTimestamp.date("%s"),machineType.basename(),disks[].deviceName.list(),guestAccelerators[0].acceleratorType.basename())')
nodes=$(retry minikube kubectl -- get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.providerID}{" "}{.metadata.creationTimestamp}{"\n"}{end}')

joined=()
while read -r name provider_id created; do
  if [ -z "$name" ]; then
    continue
  fi
  case "$provider_id" in
    "gce://${project}/${ZONE}/"*)
      ;;
    *)
      continue
      ;;
  esac
  instance_created=$(awk -F '\t' -v name="$name" '$1 == name {print int($5)}' <<< "$instances")
  if [ -z "$instance_created" ] || [ "$(date -d "$created" +%s)" -lt "$instance_created" ]; then
    minikube kubectl -- delete node "$name"
    continue
  fi
  minikube kubectl -- label node "$name" node-role.kubernetes.io/worker= --overwrite
  joined+=("$name")
done <<< "$nodes"

if [ ! -d "/sys/class/net/${INTERFACE}" ]; then
  sudo ip link add "$INTERFACE" type wireguard
fi
if ! sudo test -f /etc/wireguard/minikube-gce-worker.key; then
  wg genkey | sudo install -D -m 600 /dev/stdin /etc/wireguard/minikube-gce-worker.key
fi
sudo wg set "$INTERFACE" private-key /etc/wireguard/minikube-gce-worker.key
sudo ip link set "$INTERFACE" mtu "$MTU" up
public_key=$(sudo wg show "$INTERFACE" public-key)
lan_interface=$(ip -4 -o route show default | awk 'NR == 1 {print $5}')
lan_cidr=$(ip -4 -o route show dev "$lan_interface" scope link proto kernel | awk 'NR == 1 {print $1}')
minikube_ip=$(minikube ip)

running=$(awk -F '\t' '$2 == "RUNNING" && $4 != ""' <<< "$instances")
names=()
worker_ips=()
external_ips=()
started=()
machine_types=()
disk_names=()
accelerators=()
while read -r name status ip external_ip created start machine_type disk_name_list accelerator; do
  if [ -z "$name" ]; then
    continue
  fi
  names+=("$name")
  worker_ips+=("$ip")
  external_ips+=("$external_ip")
  started+=("${start%.*}")
  machine_types+=("$machine_type")
  disk_names+=("$disk_name_list")
  accelerators+=("$accelerator")
done <<< "$running"

peers=$(sudo wg show "$INTERFACE" dump | awk 'NR > 1 {print $1, $3, $4}')
while read -r peer endpoint allowed_ip; do
  if [ -z "$peer" ]; then
    continue
  fi
  if ! awk -F '\t' -v ip="$allowed_ip" -v endpoint="$endpoint" '$3 "/32" == ip && $4 ":51820" == endpoint {found = 1} END {exit !found}' <<< "$running"; then
    sudo wg set "$INTERFACE" peer "$peer" remove
    sudo ip route del "$allowed_ip" dev "$INTERFACE"
  fi
done <<< "$peers"

admit_workers "$FIREWALL_TAG" "${worker_ips[@]}"

peers=$(sudo wg show "$INTERFACE" dump | awk 'NR > 1 && $2 != "(none)" {print $4}')
token_file=$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/minikube-gce-worker.XXXXXX")
trap 'rm -f "$token_file"' EXIT
for i in "${!names[@]}"; do
  if grep -qxF "${worker_ips[$i]}/32" <<< "$peers" && grep -qxF "${names[$i]}" <<< "$(printf '%s\n' "${joined[@]}")"; then
    continue
  fi

  if [ -n "${accelerators[$i]}" ] && ! grep -qxF cache <<< "${disk_names[$i]//,/$'\n'}"; then
    # A read-write disk attaches to one instance at a time, so each instance of a group takes any of the group's disks no other instance holds: https://docs.cloud.google.com/compute/docs/disks/sharing-disks-between-vms
    # The Compute API rejected "name ~ ... AND -users:*" as "Invalid list filter expression" while gcloud still exited 0 with an empty list
    cache_disks=$(retry gcloud compute disks list --zones "$ZONE" --format 'value(name,users[0].basename())')
    cache_disk=$(awk -F '\t' -v prefix="${names[$i]%-*}-cache" 'index($1, prefix) == 1 && $2 == "" {print $1; exit}' <<< "$cache_disks")
    if [ -z "$cache_disk" ]; then
      # cluster-autoscaler removes a node before the deletion of its instance releases the disk, so a blank disk created meanwhile would throw the filled one away
      cache_disk_holders=$(awk -F '\t' -v prefix="${names[$i]%-*}-cache" 'index($1, prefix) == 1 && $2 != "" {print $2}' <<< "$cache_disks")
      leaving_holders=$(awk -F '\t' 'NR == FNR {status[$1] = $2; next} $1 != "" && status[$1] != "RUNNING"' <(printf '%s\n' "$instances") <(printf '%s\n' "$cache_disk_holders"))
      if [ -n "$leaving_holders" ]; then
        echo "=== waiting for ${leaving_holders//$'\n'/ } to release its disk"
        continue
      fi
      cache_disk="${names[$i]%-*}-cache-${names[$i]##*-}$(date +%s)"
      gcloud compute disks create "$cache_disk" --zone "$ZONE" --type pd-balanced --size "${CACHE_DISK_SIZE_GB}GB"
    fi
    if ! gcloud compute instances attach-disk "${names[$i]}" --disk "$cache_disk" --device-name cache --zone "$ZONE"; then
      echo "=== ${cache_disk} could not be attached yet"
      continue
    fi
  fi

  echo "=== peering ${names[$i]} (${worker_ips[$i]})"
  # For post-quantum resistance: https://man7.org/linux/man-pages/man8/wg.8.html
  preshared_key=$(wg genpsk)
  # gcloud compute ssh prints ssh-keygen's output to stdout the first time it generates ~/.ssh/google_compute_engine
  if ! instance_public_key=$(gcloud compute ssh "${names[$i]}" --zone "$ZONE" --tunnel-through-iap --quiet --command "sudo bash -s" <<EOS | awk 'END {print}'
set -Eeo pipefail
# bash -s reads this script from stdin, which debconf would otherwise prompt on
export DEBIAN_FRONTEND=noninteractive
if ! command -v wg > /dev/null; then
  apt-get update -q > /dev/null
  apt-get install -yq wireguard-tools > /dev/null
fi
if [ ! -f /etc/wireguard/wg0.key ]; then
  (umask 077; wg genkey > /etc/wireguard/wg0.key)
fi
cat <<EOC > /etc/wireguard/wg0.conf
[Interface]
PrivateKey = \$(< /etc/wireguard/wg0.key)
# Cilium masquerades pod traffic only on a device holding an address: https://github.com/cilium/cilium/blob/v1.16.19/pkg/datapath/linux/devices_controller.go#L544-L546
Address = ${worker_ips[$i]}/32
ListenPort = 51820
MTU = ${MTU}

[Peer]
PublicKey = ${public_key}
PresharedKey = ${preshared_key}
AllowedIPs = ${minikube_ip%.*}.0/24, ${lan_cidr}
EOC
systemctl enable wg-quick@wg0
systemctl restart wg-quick@wg0
wg pubkey < /etc/wireguard/wg0.key
EOS
); then
    if [ "$(date +%s)" -lt "$((started[i] + BOOT_SECONDS))" ]; then
      echo "=== ${names[$i]} does not accept SSH yet"
      continue
    fi
    echo "${names[$i]} did not accept SSH within ${BOOT_SECONDS}s of starting" 1>&2
    exit 1
  fi
  sudo wg set "$INTERFACE" peer "$instance_public_key" preshared-key /dev/stdin endpoint "${external_ips[$i]}:51820" allowed-ips "${worker_ips[$i]}/32" persistent-keepalive 25 <<< "$preshared_key"
  sudo ip route replace "${worker_ips[$i]}/32" dev "$INTERFACE"

  if grep -qxF "${names[$i]}" <<< "$(printf '%s\n' "${joined[@]}")"; then
    continue
  fi

  collect_join_arguments "$token_file"
  accelerator_options=""
  if [ -n "${accelerators[$i]}" ]; then
    # The same taints and label the kube-env of terraform/google/main.tf announces to cluster-autoscaler
    # A disk attached as device_name cache appears at /dev/disk/by-id/google-cache: https://docs.cloud.google.com/compute/docs/disks/disk-symlinks
    accelerator_options=" --node-label cloud.google.com/gke-accelerator=${accelerators[$i]} --nvidia --cache-device /dev/disk/by-id/google-cache"
  fi

  echo "=== joining ${names[$i]} (${worker_ips[$i]})"
  tar -c -C /opt/hippocampus/cluster/bin join-worker.sh -C ~/.docker config.json -C "${token_file%/*}" "${token_file##*/}" | gcloud compute ssh "${names[$i]}" --zone "$ZONE" --tunnel-through-iap --quiet --command "tar -x && sudo bash join-worker.sh ${join_arguments[*]} --shutdown-grace-period ${SHUTDOWN_GRACE_PERIOD} --shutdown-grace-period-critical-pods ${SHUTDOWN_GRACE_PERIOD_CRITICAL_PODS} --remote-worker-value gce --node-label node.kubernetes.io/instance-type=${machine_types[$i]}${accelerator_options} --provider-id gce://${project}/${ZONE}/${names[$i]}"
done
