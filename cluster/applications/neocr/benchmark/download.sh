#!/usr/bin/env bash
set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

usage() {
  cat <<EOS
Usage:
   download.sh DIRECTORY

Downloads OmniDocBench, OmniDocBench-JASyn and JSSODa-test into DIRECTORY,
with the evaluation code of JSSODa and an environment it runs in.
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

if [ "${#args[@]}" -ne 1 ]; then
  usage
  exit 1
fi

readonly EVAL_VERTICAL_JA_COMMIT=8faf65cb9e10841576225fda8d23056cfaf2140f

directory="${args[0]}"
mkdir -p "$directory"
cd "$directory"

for dataset in opendatalab/OmniDocBench=aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec stockmark/OmniDocBench-JASyn=73ecb24624682575bd5ebf138026e711589ae5c6 llm-jp/JSSODa-test=b38c3f83cf627a72afb1652640141ffbf81bedd6; do
  IFS="=" read -r repository revision <<< "$dataset"
  uvx --from huggingface_hub==2.6.0 hf download "$repository" --repo-type dataset --revision "$revision" --local-dir "$(basename "$repository")"
done

if [ ! -d eval_vertical_ja ]; then
  git init -q eval_vertical_ja
  git -C eval_vertical_ja remote add origin https://github.com/llm-jp/eval_vertical_ja.git
fi
git -C eval_vertical_ja fetch -q --depth 1 origin "$EVAL_VERTICAL_JA_COMMIT"
git -C eval_vertical_ja checkout -q FETCH_HEAD

uv venv -q --allow-existing --python 3.11 eval_vertical_ja/.venv
uv pip install -q --python eval_vertical_ja/.venv/bin/python "editdistance==0.8.1" "sacrebleu==2.5.1" "tqdm==4.67.1"
