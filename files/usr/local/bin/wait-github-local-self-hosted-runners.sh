#!/usr/bin/env -S bash -l

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

readonly REPOSITORY="hippocampus-dev/hippocampus"
readonly BUSY_SECONDS=3600
readonly POLL_SECONDS=30

busy_runners() {
  curl -fsSL -H "Accept: application/vnd.github+json" -H @<(printf 'Authorization: Bearer %s\n' "$GITHUB_TOKEN") -H "X-GitHub-Api-Version: 2022-11-28" "https://api.github.com/repos/${REPOSITORY}/actions/runners?per_page=100" | jq -re '[.runners[] | select(.busy and any(.labels[]; .name == "local")) | .name] | join(" ")'
}

deadline=$(($(date +%s) + BUSY_SECONDS))
runners=$(busy_runners)
until [ "$(date +%s)" -ge "$deadline" ] || [ -z "$runners" ]; do
  sleep "$POLL_SECONDS"
  # Unreadable counts as busy; poweroff cannot be undone
  runners=$(busy_runners) || runners=unreadable
done

if [ -n "$runners" ]; then
  echo "Local runners stayed busy for ${BUSY_SECONDS}s: ${runners}" 1>&2
  exit 1
fi
