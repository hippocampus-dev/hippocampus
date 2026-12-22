#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

readonly PROJECTS_DIRECTORY=~/.config/claudex/config/projects
# Written by the ExecStop of files/home/kai/bin/claudex
readonly INTERRUPTED_DIRECTORY=~/.local/state/claudex/interrupted

if [ ! -d "$PROJECTS_DIRECTORY" ]; then
  echo "No transcripts under ${PROJECTS_DIRECTORY}" 1>&2
  exit 1
fi

records=""
if [ -d "$INTERRUPTED_DIRECTORY" ]; then
  # The sandbox can write here too, and xargs below splits a name on blanks and quotes
  records=$(find "$INTERRUPTED_DIRECTORY" -mindepth 1 -maxdepth 1 -regextype posix-extended -regex '.*/[0-9]+\.json' -type f)
fi

sessions=$(
  while IFS= read -r record; do
    [ -n "$record" ] || continue

    # send-keys runs the name, and the sandbox can write the record's source
    session=$(jq -r 'select(.kind == "interactive") | .sessionId' "$record")
    if [[ ! "$session" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; then
      continue
    fi

    transcript=$(find -L "$PROJECTS_DIRECTORY" -mindepth 2 -maxdepth 2 -name "${session}.jsonl" -type f | awk 'NR==1')
    [ -n "$transcript" ] || continue

    # claude --resume scopes to the cwd it started in, not where it ended
    printf '%s\t%s\n' "$session" "$(jq -r 'select(.cwd) | .cwd' "$transcript" | awk 'NR==1')"
  done <<< "$records"
)

if [ -z "$sessions" ]; then
  echo "No claudex session was open at shutdown"
  xargs -r rm -f <<< "$records"
  exit 0
fi

running_units=$(systemctl --user list-units --type=service --plain --no-legend "claudex-*")
if [ -n "$running_units" ]; then
  echo "A claudex session is still running - finish it before resuming" 1>&2
  exit 1
fi

if [ -z "$TMUX_PANE" ]; then
  echo "Run this inside tmux so the windows land in a session you can see" 1>&2
  exit 1
fi

if ! own_session=$(tmux list-panes -t "$TMUX_PANE" -F "#{session_name}" | awk 'NR==1'); then
  echo "No tmux pane to open the sessions from" 1>&2
  exit 1
fi

while IFS=$'\t' read -r session directory; do
  # tmux falls back to the home directory rather than failing on a missing one
  if [ ! -d "$directory" ]; then
    echo "${session}  ${directory} is gone, skipping" 1>&2
    continue
  fi

  pane=$(tmux new-window -d -t "${own_session}:" -c "$directory" -P -F "#{pane_id}")
  tmux send-keys -t "$pane" "claudex --dangerously-skip-permissions --resume ${session}" C-m
  printf '%s  %s  %s\n' "$session" "$directory" "$pane"
done <<< "$sessions"

xargs -r rm -f <<< "$records"
