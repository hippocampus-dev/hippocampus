#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

readonly RETENTION_DAYS=7

remove_unreferenced_images() {
  local compose_images builds bases referenced used images unreferenced
  compose_images=$(docker compose -f /opt/hippocampus/docker-compose.yaml config --images)
  builds=$(docker compose -f /opt/hippocampus/docker-compose.yaml config --format json | jq -r '.services[].build | select(.) | "\(.context)/\(.dockerfile)"')
  bases=$(xargs -r awk 'toupper($1) == "FROM" { for (i = 2; i <= NF; i++) if ($i !~ /^--/) { print $i; break } }' <<< "$builds")
  referenced=$(printf '%s\n%s\n' "$compose_images" "$bases" | awk 'NF')
  if [ -z "$referenced" ]; then
    echo "no referenced image found" 1>&2
    exit 1
  fi
  # docker ps prints the name a container was created from, or the image ID once that name moved: https://github.com/moby/moby/blob/master/daemon/list.go
  used=$(docker ps -a --no-trunc --format '{{.Image}}')
  images=$(docker image ls --no-trunc --format '{{.ID}} {{.Repository}}:{{.Tag}}')
  unreferenced=$(awk -v referenced="${referenced}"$'\n'"${used}" '
    BEGIN {
      count = split(referenced, names, "\n")
      for (i = 1; i <= count; i++) {
        # compose prints a service it builds without an image key as <project>-<service> with no tag
        if (names[i] !~ /:/) names[i] = names[i] ":latest"
        referenced_names[names[i]] = 1
      }
    }
    $1 in referenced_names || $2 in referenced_names { used_ids[$1] = 1 }
    $2 !~ /<none>/ { tagged[$1] = 1 }
    { rows[NR] = $0 }
    END {
      for (i = 1; i <= NR; i++) {
        split(rows[i], fields, " ")
        if (fields[1] in used_ids) continue
        if (fields[2] !~ /<none>/) print fields[2]
        else if (!(fields[1] in tagged) && !(fields[1] in printed)) { print fields[1]; printed[fields[1]] = 1 }
      }
    }
  ' <<< "$images")
  xargs -r docker rmi <<< "$unreferenced"
}

if removes=$(pacman -Qqdt); then
  mapfile -t removes <<< "$removes"
  sudo pacman -Rns --noconfirm "${removes[@]}"
fi

sudo pacman-key --init
sudo pacman-key --populate archlinux
# [openai-chatgpt] has persistent.oaistatic.com as its only server, and pacman -Sy exits 1 when any one database fails to sync
official_configuration=$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/shutdown.XXXXXX")
trap 'rm -f "$official_configuration"' EXIT
grep -vx "Include = /etc/pacman.d/openai-chatgpt.conf" /etc/pacman.conf > "$official_configuration"
sudo pacman --config "$official_configuration" -Sy --noconfirm archlinux-keyring
sudo pacman -Sy || echo "Skipped syncing [openai-chatgpt]" 1>&2
sudo pacman -Su --noconfirm
# PID 1 rejects the reload that user@.service turns into a reexec once the host shutdown has queued its stop job ("Failed to reload user@1000.service" in /var/log/pacman.log)
if systemctl is-active --quiet "user@$(id -u).service"; then
  XDG_RUNTIME_DIR="/run/user/$(id -u)" systemctl --user daemon-reexec
fi
if systemctl is-active --quiet docker.service; then
  docker system prune --volumes --force
  remove_unreferenced_images
fi
if systemctl is-active --quiet docker-rootless.service; then
  DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock" docker system prune --volumes --force
  DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock" remove_unreferenced_images
fi

sudo paccache -rk1

# kernel-lab/.build holds kernel source directories named target, which carry no CACHEDIR.TAG
while IFS= read -r target; do
  find "$target" ! -name CACHEDIR.TAG -type f -atime "+${RETENTION_DAYS}" -delete
  find "$target" -mindepth 1 -depth -type d -empty -delete
done < <(find /opt/hippocampus -path "*/target/CACHEDIR.TAG" -printf '%h\n')

if [ -d ~/.cache/uv/archive-v0 ]; then
  # Listing a directory refreshes its atime
  while IFS= read -r archive; do
    recent=$(find "$archive" -type f ! -atime "+${RETENTION_DAYS}" -print -quit)
    if [ -z "$recent" ]; then
      rm -rf "$archive"
    fi
  done < <(find ~/.cache/uv/archive-v0 -mindepth 1 -maxdepth 1 -type d)
fi
if [ -d ~/.cache/go-build ]; then
  find ~/.cache/go-build -type f -atime "+${RETENTION_DAYS}" -delete
fi
if [ -d ~/.npm/_cacache ]; then
  find ~/.npm/_cacache -type f -atime "+${RETENTION_DAYS}" -delete
fi
if [ -d ~/.bun/install ]; then
  find ~/.bun/install -type f -atime "+${RETENTION_DAYS}" -delete
fi

if [ -d ~/.gradle/caches ]; then
  find ~/.gradle/caches -maxdepth 1 -type d -name "[0-9]*" | sort -V | head -n -1 | xargs -r rm -rf
fi

if [ -d ~/.cache/JetBrains ]; then
  for product in IntelliJIdea AndroidStudio; do
    find ~/.cache/JetBrains -maxdepth 1 -type d -name "${product}*" | sort -V | head -n -1 | xargs -r rm -rf
  done
fi

if [ -d ~/.cache/ms-playwright ]; then
  for browser in chromium chromium_headless_shell firefox webkit; do
    find ~/.cache/ms-playwright -maxdepth 1 -type d -name "${browser}-*" | sort -V | head -n -1 | xargs -r rm -rf
  done
fi

while IFS= read -r directory; do
  if [ ! -d "${directory}/.git" ]; then
    continue
  fi
  (
    revision="$(basename "$directory").rev"

    cd "$directory"
    if git rev-parse --abbrev-ref --symbolic-full-name @{u} > /dev/null 2>&1; then
      git pull
    fi
    current_revision=$(git rev-parse HEAD)
    if [ ! -f "$revision" ] || [ "$(cat "$revision")" != "$current_revision" ]; then
      git clean -fdx
      makepkg -si --noconfirm || true
      git clean -ffdx
      echo "$current_revision" > "$revision"
    fi
  )
done < <(find /usr/local/src -mindepth 1 -maxdepth 1 -type d)
