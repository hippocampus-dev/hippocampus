#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

# Deletes the cache disks files/usr/local/bin/minikube-gce-worker.sh creates once they have been detached for RETENTION_SECONDS

readonly ZONE=asia-northeast1-a
readonly RETENTION_SECONDS=86400

# The Compute API rejected "name ~ ... AND -users:*" as "Invalid list filter expression" while gcloud still exited 0 with an empty list
disks=$(gcloud compute disks list --zones "$ZONE" --format 'csv[no-heading](name,users[0].basename(),lastDetachTimestamp,lastAttachTimestamp,creationTimestamp)')
while IFS=, read -r disk user detached attached created; do
  case "$disk" in
    minikube-gce-worker-gpu-*-cache-*)
      ;;
    *)
      continue
      ;;
  esac
  if [ -n "$user" ]; then
    continue
  fi
  # files/usr/local/bin/minikube-gce-worker.sh never detaches a disk itself, leaving it to the deletion of the instance
  if [ "$(date -d "${detached:-${attached:-$created}}" +%s)" -lt "$(($(date +%s) - RETENTION_SECONDS))" ]; then
    gcloud compute disks delete "$disk" --zone "$ZONE" --quiet
  fi
done <<< "$disks"
