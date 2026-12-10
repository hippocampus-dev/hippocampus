#!/usr/bin/env bash

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

devices=$(pactl -f json list sinks | jq -r '.[] | select(.properties["device.api"] != null) | .index')
for sink in $devices; do
  pactl set-sink-volume "$sink" 25%
done

pactl subscribe | while IFS= read -r event; do
  if echo "$event" | grep -q "Event 'new' on sink #"; then
    sink=${event##*#}
    if pactl -f json list sinks | jq -e --argjson index "$sink" '.[] | select(.index == $index and .properties["device.api"] != null)' > /dev/null; then
      pactl set-sink-volume "$sink" 25%
    fi
  fi
done
