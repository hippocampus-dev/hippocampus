import re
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

# https://huggingface.co/lightonai/LightOnOCR-3-4B#prompt-modes
PLACEHOLDER = re.compile(r"!\[([a-z_]+)(\+?)\]\((\d+),(\d+),(\d+),(\d+)\)")
FORMATS: dict[str, typing.Literal["html"]] = {"table": "html", "chart": "html"}


class LightonocrRecognizer(neocr.recognizer.Recognizer):
    def __init__(
        self,
        path: str,
        longest_edge: int,
        max_new_tokens: int,
        temperature: float,
        top_p: float,
        gpu_memory_utilization: float,
        engine: dict[str, typing.Any],
        dtype: torch.dtype,
    ):
        self.llm = vllm.LLM(
            **{
                "model": path,
                "dtype": dtype,
                # A page of longest_edge pixels on each side takes a token for each 32 by 32 pixels
                "max_model_len": max_new_tokens + (longest_edge // 32) ** 2 + 512,
                "gpu_memory_utilization": gpu_memory_utilization,
                "limit_mm_per_prompt": {"image": 1, "video": 0},
                "mm_processor_cache_gb": 0,
                # vLLM sizes the image encoder for the 16,777,216 pixels of preprocessor_config.json otherwise, far above the pages resized here
                "mm_processor_kwargs": {"max_pixels": longest_edge**2},
                # Each sequence holds a state block of the model's linear attention, which the 256 sequences vLLM defaults to outnumber at a small gpu_memory_utilization
                "max_num_seqs": 32,
                # vLLM reserves the activations of this many tokens, by default more than a page of longest_edge pixels takes
                "max_num_batched_tokens": (longest_edge // 32) ** 2 + 512,
                **engine,
            }
        )
        self.parameters = vllm.SamplingParams(
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_new_tokens,
            repetition_detection=neocr.generation.REPETITION,
        )
        self.tokenizer = self.llm.get_tokenizer()
        self.longest_edge = longest_edge

    def recognize(
        self, image: PIL.Image.Image, cancelled: threading.Event
    ) -> tuple[list[neocr.model.Block], bool, str]:
        return next(
            iter(self.recognize_pages([image], cancelled)), ([], False, self.name)
        )

    def recognize_pages(
        self, images: list[PIL.Image.Image], cancelled: threading.Event
    ) -> list[tuple[list[neocr.model.Block], bool, str]]:
        with neocr.telemetry.tracer.start_as_current_span("lightonocr.recognize_pages"):
            conversations = []
            for image in images:
                resized = image.copy()
                resized.thumbnail((self.longest_edge, self.longest_edge))
                conversations.append(
                    [
                        {
                            "role": "user",
                            "content": [
                                {"type": "image_pil", "image_pil": resized},
                                {"type": "text", "text": "grounding"},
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
                # Each placeholder precedes its block, so split leaves the text before the first one at index 0
                parts = PLACEHOLDER.split(text)
                blocks = []
                for i in range(1, len(parts), 7):
                    category, continued, *coordinates = parts[i : i + 6]
                    left, top, right, bottom = (int(c) for c in coordinates)
                    blocks.append(
                        neocr.model.Block(
                            category=category,
                            bbox=(
                                round(left * image.width / 1000),
                                round(top * image.height / 1000),
                                round(right * image.width / 1000),
                                round(bottom * image.height / 1000),
                            ),
                            format=FORMATS.get(category, "markdown"),
                            content=parts[i + 6].strip(),
                            continued=continued == "+",
                        )
                    )
                results.append((blocks, truncated, self.name))
            return results
