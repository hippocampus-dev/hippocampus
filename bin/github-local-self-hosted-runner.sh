#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

usage() {
  cat <<EOS
Usage:
   github-local-self-hosted-runner.sh <index>

Register a self-hosted runner as local-runner-<host>-<user>-<index> and keep it
taking one job at a time. That name is stable across reboots, so a registration
a shutdown left behind is replaced on the next start instead of accumulating.
EOS
}

readonly REPOSITORY="hippocampus-dev/hippocampus"
# cargo reads .cargo/config.toml from every parent of the job's directory, so no parent may be writable by another account: https://doc.rust-lang.org/cargo/reference/config.html#hierarchical-structure
readonly CACHE_DIRECTORY="${XDG_CACHE_HOME:-${HOME}/.cache}/github-local-self-hosted-runner"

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

if [ "${#args[@]}" -eq 0 ]; then
  usage
  exit 1
fi

# A job's container runs as the root of docker.service and leaves files owned by it in the work directory
remove_work() {
  if ! rm -rf "$work"; then
    docker run --rm -v "${CACHE_DIRECTORY}:${CACHE_DIRECTORY}" ubuntu:22.04 rm -rf "$work"
  fi
}

cleanup() {
  local status=$?
  set +e
  if [ -f .runner ]; then
    token=$(curl -fsSL --retry 5 --retry-all-errors -X POST -H "Accept: application/vnd.github+json" -H @<(printf 'Authorization: Bearer %s\n' "$GITHUB_TOKEN") -H "X-GitHub-Api-Version: 2022-11-28" "https://api.github.com/repos/${REPOSITORY}/actions/runners/remove-token" | jq -re '.token')

    ./config.sh remove --token "$token"
  fi
  remove_work
  rm -rf "$t"
  exit "$status"
}

t=$(mktemp -d --tmpdir=/var/tmp)
trap cleanup EXIT

cd "$t"

if [ -z "$GITHUB_TOKEN" ]; then
  echo "Please declare required environment variables: GITHUB_TOKEN" 1>&2
  exit 1
fi

version=$(curl -fsSL --retry 5 --retry-all-errors -H "Accept: application/vnd.github+json" -H @<(printf 'Authorization: Bearer %s\n' "$GITHUB_TOKEN") -H "X-GitHub-Api-Version: 2022-11-28" https://api.github.com/repos/actions/runner/releases/latest | jq -re '.tag_name' | sed 's/^v//')

curl -fsSL --retry 5 --retry-all-errors "https://github.com/actions/runner/releases/download/v${version}/actions-runner-linux-x64-${version}.tar.gz" -o actions-runner-linux-x64.tar.gz
tar xzf actions-runner-linux-x64.tar.gz
rm actions-runner-linux-x64.tar.gz

environment_override_c="${t}/environment_override.c"
environment_override_so="${t}/environment_override.so"

cat <<EOS > "$environment_override_c"
#define _GNU_SOURCE
#include <string.h>
#include <dlfcn.h>

char *getenv(const char *name) {
    char *(*original_getenv)(const char *) = (char *(*)(const char *))dlsym(RTLD_NEXT, "getenv");

    if (strcmp(name, "RAILS_MASTER_KEY") == 0) return "";

    return original_getenv(name);
}
EOS

gcc -shared -fPIC -o "$environment_override_so" "$environment_override_c" -ldl

while true; do
  token=$(curl -fsSL --retry 5 --retry-all-errors -X POST -H "Accept: application/vnd.github+json" -H @<(printf 'Authorization: Bearer %s\n' "$GITHUB_TOKEN") -H "X-GitHub-Api-Version: 2022-11-28" "https://api.github.com/repos/${REPOSITORY}/actions/runners/registration-token" | jq -re '.token')

  mkdir -p "$CACHE_DIRECTORY"
  work=$(mktemp -d --tmpdir="$CACHE_DIRECTORY")

  ./config.sh --url "https://github.com/${REPOSITORY}" --token "$token" --name "local-runner-${HOSTNAME}-${USER}-${args[0]}" --work "$work" --labels self-hosted,Linux,X64,local --ephemeral --replace --unattended

  LD_PRELOAD="$environment_override_so" ./run.sh || true

  remove_work
done
