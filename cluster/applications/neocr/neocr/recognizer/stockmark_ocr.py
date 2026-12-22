import json
import math
import threading
import typing

import PIL.Image
import torch
import vllm

import neocr.generation
import neocr.model
import neocr.recognizer
import neocr.repetition
import neocr.telemetry

# https://huggingface.co/stockmark/Stockmark-OCR#4-output-format
FORMATS: dict[str, typing.Literal["html", "latex"]] = {
    "table": "html",
    "formula": "latex",
}


class StockmarkOcrRecognizer(neocr.recognizer.Recognizer):
    def __init__(
        self,
        path: str,
        max_new_tokens: int,
        gpu_memory_utilization: float,
        engine: dict[str, typing.Any],
        dtype: torch.dtype,
    ):
        # https://huggingface.co/stockmark/Stockmark-OCR#1-launch-the-server, whose pages take up to about 3,500 tokens
        self.llm = vllm.LLM(
            **{
                "model": path,
                "dtype": dtype,
                "max_model_len": max_new_tokens + 4096,
                "gpu_memory_utilization": gpu_memory_utilization,
                "limit_mm_per_prompt": {"image": 1, "video": 0},
                # Each page is read once, so its preprocessed image is never looked up again
                "mm_processor_cache_gb": 0,
                # vLLM sizes the image encoder for the 16,777,216 pixels of preprocessor_config.json otherwise, far above the 3.6MP pages are resized to
                "mm_processor_kwargs": {"max_pixels": 3_600_000},
                **engine,
            }
        )
        self.parameters = vllm.SamplingParams(
            temperature=0.0,
            max_tokens=max_new_tokens,
            repetition_detection=neocr.generation.REPETITION,
        )
        self.tokenizer = self.llm.get_tokenizer()

    def recognize(
        self, image: PIL.Image.Image, cancelled: threading.Event
    ) -> tuple[list[neocr.model.Block], bool, str]:
        return next(
            iter(self.recognize_pages([image], cancelled)), ([], False, self.name)
        )

    def recognize_pages(
        self, images: list[PIL.Image.Image], cancelled: threading.Event
    ) -> list[tuple[list[neocr.model.Block], bool, str]]:
        with neocr.telemetry.tracer.start_as_current_span(
            "stockmark_ocr.recognize_pages"
        ):
            if cancelled.is_set():
                return []
            conversations = []
            for image in images:
                # smart_resize of https://huggingface.co/stockmark/Stockmark-OCR/blob/main/stockmark_ocr_client.py, the 2.5-3.6MP the model is trained on
                factor = 32
                height = round(image.height / factor) * factor
                width = round(image.width / factor) * factor
                if height * width > 3_600_000:
                    beta = math.sqrt(image.height * image.width / 3_600_000)
                    height = max(
                        factor, math.floor(image.height / beta / factor) * factor
                    )
                    width = max(
                        factor, math.floor(image.width / beta / factor) * factor
                    )
                elif height * width < 2_500_000:
                    beta = math.sqrt(2_500_000 / (image.height * image.width))
                    height = math.ceil(image.height * beta / factor) * factor
                    width = math.ceil(image.width * beta / factor) * factor
                conversations.append(
                    [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image_pil",
                                    "image_pil": image.resize(
                                        (width, height), PIL.Image.Resampling.LANCZOS
                                    ),
                                },
                                {"type": "text", "text": "STMK OCR"},
                            ],
                        }
                    ]
                )
            outputs = neocr.generation.chat(
                self.llm,
                conversations,
                self.parameters,
                cancelled,
                chat_template_kwargs={"enable_thinking": False},
            )
            if outputs is None:
                return []

            results = []
            for image, output in zip(images, outputs, strict=True):
                text = output.outputs[0].text
                truncated = output.outputs[0].finish_reason in ("length", "repetition")
                if truncated:
                    text = self.tokenizer.decode(
                        neocr.repetition.trim(list(output.outputs[0].token_ids)),
                        skip_special_tokens=True,
                    )
                # Decoded one by one, so a page cut short keeps the blocks it finished, and one whose list is left unclosed counts as stopped short
                decoder = json.JSONDecoder()
                position = text.find("[") + 1
                blocks = []
                while position > 0:
                    start = text.find("{", position)
                    if start < 0:
                        break
                    try:
                        block, position = decoder.raw_decode(text, start)
                    except json.JSONDecodeError:
                        break
                    left, top, right, bottom = block["bbox"]
                    blocks.append(
                        neocr.model.Block(
                            category=block["class"],
                            bbox=(
                                round(left * image.width / 1000),
                                round(top * image.height / 1000),
                                round(right * image.width / 1000),
                                round(bottom * image.height / 1000),
                            ),
                            format=FORMATS.get(block["class"], "markdown"),
                            content=block["contents"],
                        )
                    )
                truncated = truncated or not text[position:].lstrip().startswith("]")
                results.append((blocks, truncated, self.name))
            return results
