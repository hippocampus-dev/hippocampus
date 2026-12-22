import hashlib
import json
import os

import benchmark.settings

ANNOTATIONS = {
    "omnidocbench": "OmniDocBench/OmniDocBench.json",
    "omnidocbench-jasyn": "OmniDocBench-JASyn/OmniDocBench_JASyn.json",
}


def pages(s: benchmark.settings.Settings) -> dict[str, str]:
    """Returns the path of each page image of the dataset by the name its prediction takes."""
    directory = os.path.expanduser(s.benchmark_directory)
    if s.dataset == "jssoda":
        with open(
            os.path.join(directory, "JSSODa-test/image_metadata_test.jsonl")
        ) as f:
            images = {
                record["id"]: os.path.join(
                    directory,
                    "JSSODa-test",
                    record["output_path"].removeprefix("./data/synthesized/"),
                )
                for record in map(json.loads, f)
            }
    else:
        annotation = os.path.join(directory, ANNOTATIONS[s.dataset])
        with open(annotation) as f:
            images = {
                os.path.splitext(page["page_info"]["image_path"])[0]: os.path.join(
                    os.path.dirname(annotation),
                    "images",
                    page["page_info"]["image_path"],
                )
                for page in json.load(f)
            }
    if s.sample is None:
        return images
    names = sorted(images, key=lambda name: hashlib.sha256(name.encode()).hexdigest())
    return {name: images[name] for name in names[: s.sample]}


def predictions(s: benchmark.settings.Settings) -> str:
    return os.path.join(
        os.path.expanduser(s.benchmark_directory),
        "predictions",
        s.dataset,
        s.recognizer,
    )
