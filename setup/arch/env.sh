#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

_GROUPS=(
  docker
  libvirt
  video
  wireshark
)

_SERVICES=(
  nftables.service
  libvirtd.service
  docker.service
  docker-rootless.service
  minikube.service
  minikube-context.service
  minikube-orphan.service
  minikube-reset.service
  minikube-socat.service
  hippocampus-compose.service
  github-local-self-hosted-runner@{1..9}.service
  bluetooth.service
  lifecycle.service
  nfs-server.service
  xrdp.service
  microsocks.service
  run-claudex-pts.mount
  home-kai-.cache-meegeren.mount
  home-kai-.cache-neocr.mount
  home-kai-.cache-privacy\\x2dfilter.mount
  cpu-frequency-limit.service
  #backup.timer
  mirror-registry-garbage-collect.timer
  minikube-worker.timer
  minikube-gce-worker.timer
  minikube-fstrim.timer
  scrub.timer
  sync.timer
  a9-spotify-play.timer
)

_USER_SERVICES=(
  pactl-subscribe.service
  ttyd.service
  square-webcam.service
  rclone-gdrive.service
  rclone-vault.service
  teleput-server.service
  confidant.service
  x11vnc.service
  a9-bluetooth-connect.service
  mpris-proxy.service
  claude-daily-task.timer
)
