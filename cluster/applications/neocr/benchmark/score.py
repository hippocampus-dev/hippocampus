import html
import io
import json
import os
import re
import subprocess
import tarfile

import yaml

import benchmark.dataset
import benchmark.settings

s = benchmark.settings.Settings()

HTML_TAG = re.compile(r"<[^>]+>")


def main():
    directory = benchmark.dataset.predictions(s)
    names = [
        name
        for name in benchmark.dataset.pages(s)
        if os.path.exists(os.path.join(directory, f"{name}.json"))
    ]
    if len(names) == 0:
        raise SystemExit(f"{directory} holds no prediction, which make predict writes")
    wanted = set(names)
    root = os.path.expanduser(s.benchmark_directory)
    output = f"{directory}.score"
    os.makedirs(output, exist_ok=True)
    predictions = []
    for name in names:
        with open(os.path.join(directory, f"{name}.json")) as f:
            predictions.append(json.load(f))
    summary = {
        "pages": len(names),
        "truncated": sum(prediction["truncated"] for prediction in predictions),
        "seconds_per_page": sum(prediction["seconds"] for prediction in predictions)
        / len(predictions),
    }

    if s.dataset == "jssoda":
        with open(os.path.join(root, "JSSODa-test/image_metadata_test.jsonl")) as f:
            metadata = [line for line in f if json.loads(line)["id"] in wanted]
        with open(os.path.join(output, "metadata.jsonl"), "w") as f:
            f.writelines(metadata)
        with open(os.path.join(output, "predictions.jsonl"), "w") as f:
            for name in names:
                with open(os.path.join(directory, f"{name}.md")) as markdown:
                    text = html.unescape(
                        HTML_TAG.sub("", markdown.read().replace("$$", ""))
                    )
                text = re.sub(r"^#+ ", "", text, flags=re.MULTILINE)
                f.write(
                    json.dumps({"id": name, "pred": text}, ensure_ascii=False) + "\n"
                )
        subprocess.run(
            [
                os.path.join(root, "eval_vertical_ja/.venv/bin/python"),
                os.path.join(root, "eval_vertical_ja/scripts/eval_ocr.py"),
                "--pred_file",
                os.path.join(output, "predictions.jsonl"),
                "--test_metadata_file",
                os.path.join(output, "metadata.jsonl"),
            ],
            check=True,
        )
        with open(os.path.join(output, "average_predictions.jsonl")) as f:
            averages = json.load(f)
        with open(os.path.join(output, "cer_predictions.jsonl")) as f:
            cers = [json.loads(line)["cer"] for line in f]
        summary["cer"] = sum(cers) / len(cers)
        summary["cer_by_layout"] = averages["cer"]
    else:
        with open(os.path.join(root, benchmark.dataset.ANNOTATIONS[s.dataset])) as f:
            ground_truth = [
                page
                for page in json.load(f)
                if os.path.splitext(page["page_info"]["image_path"])[0] in wanted
            ]
        with open(os.path.join(output, "ground_truth.json"), "w") as f:
            json.dump(ground_truth, f, ensure_ascii=False)
        # configs/end2end.yaml of OmniDocBench, reading what the image is handed in /work
        configuration = {
            "end2end_eval": {
                "metrics": {
                    "text_block": {"metric": ["Edit_dist"]},
                    "display_formula": {
                        "metric": ["Edit_dist", "CDM"],
                        "cdm_workers": s.workers,
                    },
                    "table": {
                        "metric": ["TEDS", "Edit_dist"],
                        "teds_workers": s.workers,
                    },
                    "reading_order": {"metric": ["Edit_dist"]},
                },
                "dataset": {
                    "dataset_name": "end2end_dataset",
                    "ground_truth": {"data_path": "/work/ground_truth.json"},
                    "prediction": {"data_path": f"/work/{s.recognizer}"},
                    "match_method": "quick_match",
                    "match_workers": s.workers,
                    "quick_match_truncated_timeout_sec": 300,
                    "match_timeout_sec": 420,
                    "timeout_fallback_max_chunk_span": 10,
                    "timeout_fallback_order_penalty": 0.1,
                },
            }
        }
        with open(os.path.join(output, "end2end.yaml"), "w") as f:
            yaml.safe_dump(configuration, f)
        container = subprocess.run(
            ["docker", "create", "--pull", "never", "neocr-benchmark"],
            stdout=subprocess.PIPE,
            text=True,
            check=True,
        ).stdout.strip()
        try:
            # Handed over as a tar stream rather than bind mounted, owned by the image's nonroot user
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode="w") as tar:

                def owned(info: tarfile.TarInfo) -> tarfile.TarInfo:
                    info.uid, info.gid = 65532, 65532
                    info.mode = 0o755 if info.isdir() else 0o644
                    return info

                tar.add(
                    os.path.join(output, "ground_truth.json"),
                    "ground_truth.json",
                    filter=owned,
                )
                tar.add(
                    os.path.join(output, "end2end.yaml"), "end2end.yaml", filter=owned
                )
                tar.add(directory, s.recognizer, filter=owned)
            subprocess.run(
                ["docker", "cp", "-", f"{container}:/work"],
                input=archive.getvalue(),
                check=True,
            )
            subprocess.run(["docker", "start", "--attach", container], check=True)
            with (
                subprocess.Popen(
                    ["docker", "cp", f"{container}:/work/result", "-"],
                    stdout=subprocess.PIPE,
                ) as process,
                tarfile.open(fileobj=process.stdout, mode="r|") as tar,
            ):
                tar.extractall(output, filter="data")
            if process.returncode != 0:
                raise subprocess.CalledProcessError(process.returncode, process.args)
        finally:
            subprocess.run(
                ["docker", "rm", "--force", container], capture_output=True, check=False
            )
        with open(
            os.path.join(
                output, "result", f"{s.recognizer}_quick_match_run_summary.json"
            )
        ) as f:
            notebook = json.load(f)["notebook_metric_summary"]
        metrics = notebook["metrics"]
        summary["text_edit"] = metrics["text_block_Edit_dist"]["raw"]
        summary["formula_cdm"] = metrics["display_formula_CDM"]["raw"]
        summary["table_teds"] = metrics["table_TEDS"]["raw"]
        summary["reading_order_edit"] = metrics["reading_order_Edit_dist"]["raw"]
        summary["overall"] = notebook["overall_notebook"]
    with open(os.path.join(output, "summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
