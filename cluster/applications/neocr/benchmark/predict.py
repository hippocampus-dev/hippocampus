import datetime
import json
import logging
import os
import threading
import time
import typing

import dotenv
import PIL.Image
import PIL.ImageOps
import pythonjsonlogger.jsonlogger

import benchmark.dataset
import benchmark.settings
import neocr.loading

s = benchmark.settings.Settings()

if s.is_debug():
    dotenv.load_dotenv(override=True)


class JsonFormatter(pythonjsonlogger.jsonlogger.JsonFormatter):
    def add_fields(
        self,
        log_record: dict[str, typing.Any],
        record: logging.LogRecord,
        message_dict: dict[str, typing.Any],
    ):
        now = datetime.datetime.now()
        log_record["name"] = record.name
        log_record["time"] = now.isoformat()
        log_record["severitytext"] = record.levelname

        super().add_fields(log_record, record, message_dict)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
if s.is_debug():
    handler.setFormatter(
        logging.Formatter(
            "time=%(asctime)s name=%(name)s severitytext=%(levelname)s body=%(message)s"
        )
    )
logging.basicConfig(level=s.convert_log_level(), handlers=[handler])
logger = logging.getLogger(__name__)

# Blocks OmniDocBench scores no text of, as https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/configs/pipelines/PaddleOCR-VL-1.8.yaml leaves them out of Markdown
# formula_number is not among the labels https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/common/result/converter/markdown_format_funcs.py writes
IGNORED_CATEGORIES = {
    "aside_text",
    "chart",
    "figure",
    "footer",
    "footer_image",
    "footnote",
    "formula_number",
    "header",
    "header_image",
    "image",
    "number",
    "page_footer",
    "page_header",
    "page_number",
    "seal",
}
HEADINGS = {"doc_title": "# ", "paragraph_title": "## "}


def main():
    recognizer = neocr.loading.load_recognizer(
        s.config_file, s.recognizer, s.model_directory, s.device
    )
    directory = benchmark.dataset.predictions(s)
    os.makedirs(directory, exist_ok=True)
    pages = [
        (name, path)
        for name, path in benchmark.dataset.pages(s).items()
        if not os.path.exists(os.path.join(directory, f"{name}.json"))
    ]
    for first in range(0, len(pages), s.batch_size):
        batch = pages[first : first + s.batch_size]
        images = [
            PIL.ImageOps.exif_transpose(PIL.Image.open(path)).convert("RGB")
            for _, path in batch
        ]
        started = time.monotonic()
        results = recognizer.recognize_pages(images, threading.Event())
        # The pages of a batch are read together, so each takes its share of the time
        seconds = (time.monotonic() - started) / len(batch)
        for (name, _), (blocks, truncated, _) in zip(batch, results, strict=True):
            paragraphs = []
            for block in blocks:
                if block.category in IGNORED_CATEGORIES or not block.content:
                    continue
                if block.format == "latex":
                    paragraphs.append(f"$$\n{block.content}\n$$")
                else:
                    paragraphs.append(HEADINGS.get(block.category, "") + block.content)
            with open(os.path.join(directory, f"{name}.md"), "w") as f:
                f.write("\n\n".join(paragraphs))
            output = os.path.join(directory, f"{name}.json")
            # Written last and renamed into place, so a page interrupted while being read or written is read again on the next run
            with open(f"{output}.partial", "w") as f:
                json.dump(
                    {
                        "blocks": [block.model_dump() for block in blocks],
                        "truncated": truncated,
                        "seconds": seconds,
                    },
                    f,
                    ensure_ascii=False,
                )
            os.replace(f"{output}.partial", output)
        logger.info(f"{first + len(batch)}/{len(pages)} {seconds:.1f}s per page")


if __name__ == "__main__":
    main()
