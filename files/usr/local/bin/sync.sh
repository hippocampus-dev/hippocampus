#!/usr/bin/env -S bash -l

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

mkdir -p ~/.local/share/fish
touch ~/.local/share/fish/fish_history
remote=$(gcloud storage cat gs://kaidotio-sync/home/kai/.local/share/fish/fish_history)
if [ "$(awk 'NR <= 2' ~/.local/share/fish/fish_history)" != "$(awk 'NR <= 2' <<< "$remote")" ]; then
  { printf '%s\n' "$remote"; cat ~/.local/share/fish/fish_history; } > ~/.local/share/fish/fish_history.tmp
  mv ~/.local/share/fish/fish_history.tmp ~/.local/share/fish/fish_history
fi
gcloud storage cp ~/.local/share/fish/fish_history gs://kaidotio-sync/home/kai/.local/share/fish/fish_history

mkdir -p ~/.config/hippocampus/cluster
[ -f ~/.config/hippocampus/cluster/env.sh ] && gcloud storage cp ~/.config/hippocampus/cluster/env.sh gs://kaidotio-sync/home/kai/.config/hippocampus/cluster/env.sh
gcloud storage cp gs://kaidotio-sync/home/kai/.config/hippocampus/cluster/env.sh ~/.config/hippocampus/cluster/env.sh

mkdir -p ~/brain
options=()
if [ "$(find -L ~/brain -type f | wc -l)" -ne 0 ]; then
  options=(--delete-unmatched-destination-objects)
fi
gcloud storage rsync ~/brain gs://kaidotio-sync/home/kai/brain --recursive "${options[@]}"
gcloud storage rsync gs://kaidotio-sync/home/kai/brain ~/brain --recursive

mkdir -p ~/.secrets
options=()
if [ "$(find -L ~/.secrets -type f | wc -l)" -ne 0 ]; then
  options=(--delete-unmatched-destination-objects)
fi
gcloud storage rsync ~/.secrets gs://kaidotio-sync/home/kai/.secrets --recursive "${options[@]}"
gcloud storage rsync gs://kaidotio-sync/home/kai/.secrets ~/.secrets --recursive

# Local transcripts have been lost with no cause identified
mkdir -p ~/.config/claudex/config/projects/-opt-hippocampus
gcloud storage rsync ~/.config/claudex/config/projects/-opt-hippocampus gs://kaidotio-sync/home/kai/.config/claudex/config/projects/-opt-hippocampus --recursive
