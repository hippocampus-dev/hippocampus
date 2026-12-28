#!/usr/bin/env bash
set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

usage() {
  cat <<EOS
Usage:
   e2e.sh [NAME...]

Serves each recognizer in config.yaml, or only those named, and sends images
of Japanese documents on Wikimedia Commons to /v1/ocr, writing what each
returns to results/NAME/.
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

cd "$(dirname "${BASH_SOURCE[0]}")"

readonly IMAGES_DIRECTORY=images
readonly RESULTS_DIRECTORY=results
export PORT=58080
# Images of Japanese documents on Wikimedia Commons in the public domain or under CC BY-SA
readonly DOCUMENTS=(
  notice=8/89/The_precautionary_statement_at_YAYOI-KEN_Takatsuki_shop_on_25th_March_2021.jpg
  gazette=d/df/Official_Gazette_of_Japan%2C_February_5%2C_1920.jpg
  newspaper=9/99/Asahi-Shimbun-First-Issue-Front-Page-January_25-1879.png
  application=0/00/%E9%96%8B%E7%99%BA%E8%A1%8C%E7%82%BA%E8%A8%B1%E5%8F%AF%E7%94%B3%E8%AB%8B%E6%9B%B8.png
  letter=2/24/%E4%B8%AD%E9%87%8E%E6%AD%A3%E5%89%9B.jpg
  statistics=b/b6/Shin_gakkouseido_jissijyunnbino_annai_table7.jpg
  timetable=3/34/202506_Last_train_timetable_in_Kyoto-Kawaramachi_Station.jpg
  tax=d/d6/Vehicle_tax_notice_of_Japan.jpg
)
readonly TORCH_BACKEND="${TORCH_BACKEND:-cu130}"

mkdir -p "$IMAGES_DIRECTORY"
for document in "${DOCUMENTS[@]}"; do
  name="${document%%=*}"
  path="${document#*=}"
  file="${IMAGES_DIRECTORY}/${name}.${path##*.}"
  if [ -s "$file" ]; then
    continue
  fi
  # Downloaded aside and moved on success, so an interrupted download is not taken for a complete one on the next run
  curl -fsSL --retry 5 --retry-all-errors -o "${file}.partial" "https://upload.wikimedia.org/wikipedia/commons/${path}"
  mv "${file}.partial" "$file"
done

entries=$(uv run --extra "$TORCH_BACKEND" -- python -c 'import yaml; [print(r["name"]) for r in yaml.safe_load(open("config.yaml"))["recognizers"]]')
for entry in "${args[@]}"; do
  if [[ ! $'\n'"$entries"$'\n' =~ $'\n'"${entry}"$'\n' ]]; then
    echo "Unknown recognizer $entry" 1>&2
    exit 1
  fi
done

while IFS= read -r entry; do
  if [ "${#args[@]}" -gt 0 ] && [[ ! " ${args[*]} " =~ " ${entry} " ]]; then
    continue
  fi

  mkdir -p "${RESULTS_DIRECTORY}/${entry}"
  RECOGNIZER="$entry" uv run --extra "$TORCH_BACKEND" -- python main.py &
  pid=$!
  trap 'kill "$pid" 2>/dev/null || true' EXIT
  while ! curl -fsSo /dev/null "http://127.0.0.1:${PORT}/healthz" 2>/dev/null; do
    kill -0 "$pid"
    sleep 1
  done
  for document in "${DOCUMENTS[@]}"; do
    name="${document%%=*}"
    path="${document#*=}"
    echo "${entry}/${name}"
    curl -fsS --retry 5 --retry-all-errors -o "${RESULTS_DIRECTORY}/${entry}/${name}.json" -F "document=@${IMAGES_DIRECTORY}/${name}.${path##*.}" "http://127.0.0.1:${PORT}/v1/ocr"
  done
  kill "$pid"
  wait "$pid" || true
done <<< "$entries"

echo "e2e: ok"
