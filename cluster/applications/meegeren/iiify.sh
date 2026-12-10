#!/usr/bin/env bash
set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

usage() {
  cat <<EOS
Usage:
   iiify.sh [options] IMAGE_URL

Fetches IMAGE_URL, sends it to /v1/objects and writes to stdout an IIIF
Presentation 3 Manifest painting it on one canvas, with one tagging annotation
per object found.

Options:
   --id URL           URL the Manifest is to be published at, the base of every id in it but the image's, IMAGE_URL itself (required)
   --prompt PROMPT    Objects to find, as /v1/objects takes them
   --keep KEEP        Objects to leave out, as /v1/objects takes them
   --text             Annotate each connected region of text as well
   --endpoint URL     meegeren to send the image to (default: http://127.0.0.1:8080)
   -h, --help         Show this help
EOS
}

id=""
flags=()
endpoint=http://127.0.0.1:8080
args=()
while (( $# )); do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --id)
      id="$2"
      shift 2
      ;;
    --prompt)
      flags+=(--form-string "prompt=$2")
      shift 2
      ;;
    --keep)
      flags+=(--form-string "keep=$2")
      shift 2
      ;;
    --text)
      flags+=(--form-string text=true)
      shift
      ;;
    --endpoint)
      endpoint="$2"
      shift 2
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
args+=("$@")

if [ "${#args[@]}" -ne 1 ] || [ -z "$id" ]; then
  usage
  exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

content_type=$(curl -fsSL --retry 5 --retry-all-errors -o "${work}/image" -w "%{content_type}" "${args[0]}")
# Written to a file, which curl truncates before each retry, rather than stdout, where a failed attempt's body stays ahead of the next
if ! curl -sS --retry 5 --fail-with-body -o "${work}/objects.json" -F "image=@${work}/image" "${flags[@]}" "${endpoint}/v1/objects"; then
  if [ -f "${work}/objects.json" ]; then
    cat "${work}/objects.json" 1>&2
  fi
  exit 1
fi

jq --arg id "$id" --arg image "${args[0]}" --arg format "${content_type%%;*}" '
{
  "@context": "http://iiif.io/api/presentation/3/context.json",
  id: $id,
  type: "Manifest",
  label: {none: [$image | sub("[?#].*"; "") | sub(".*/"; "")]},
  items: [{
    id: "\($id)/canvas/1",
    type: "Canvas",
    width: .width,
    height: .height,
    items: [{
      id: "\($id)/canvas/1/page/1",
      type: "AnnotationPage",
      items: [{
        id: "\($id)/canvas/1/page/1/image",
        type: "Annotation",
        motivation: "painting",
        body: {id: $image, type: "Image", format: $format, width: .width, height: .height},
        target: "\($id)/canvas/1"
      }]
    }],
    annotations: [{
      id: "\($id)/canvas/1/objects",
      type: "AnnotationPage",
      items: [.objects | to_entries[] | {
        id: "\($id)/canvas/1/objects/\(.key)",
        type: "Annotation",
        motivation: "tagging",
        body: {type: "TextualBody", value: .value.label, language: "en", format: "text/plain"},
        target: "\($id)/canvas/1#xywh=\(.value.x),\(.value.y),\(.value.width),\(.value.height)"
      }]
    }]
  }]
}' "${work}/objects.json"
