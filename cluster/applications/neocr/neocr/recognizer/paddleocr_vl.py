import html
import re
import threading
import typing

import numpy
import PIL.Image
import torch
import transformers
import vllm
import vllm.v1.worker.gpu.sample.logits_processor

import neocr.generation
import neocr.model
import neocr.recognizer
import neocr.repetition
import neocr.telemetry

# https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/pipelines/paddleocr_vl/pipeline.py, with use_chart_recognition and use_seal_recognition off as PaddleOCR-VL-1.8.yaml below sets them
IMAGE_CATEGORIES = {"image", "header_image", "footer_image", "chart", "seal"}
PROMPTS = {
    "table": "Table Recognition:",
    "display_formula": "Formula Recognition:",
    "inline_formula": "Formula Recognition:",
}
FORMATS: dict[str, typing.Literal["latex"]] = {
    "display_formula": "latex",
    "inline_formula": "latex",
}
# https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/configs/pipelines/PaddleOCR-VL-1.8.yaml
LARGE_CATEGORIES = {
    "chart",
    "display_formula",
    "doc_title",
    "inline_formula",
    "paragraph_title",
}
# https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/pipelines/paddleocr_vl/utils.py
OTSL_TAG = re.compile(r"(<fcel>|<ecel>|<lcel>|<ucel>|<xcel>|<nl>)")
# Hiragana and katakana, leaving out ・ and ー, which Chinese writes as well
KANA = re.compile(r"[ぁ-ゖァ-ヺ]")


def overlap(a: list[float], b: list[float]) -> float:
    width = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return width * height


def area(box: list[float]) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def simplified_only(character: str) -> bool:
    """Whether a CJK ideograph is in GB 2312 but not in JIS X 0213, as the simplified forms Japanese never writes are."""
    if not "一" <= character <= "鿿":
        return False
    try:
        character.encode("euc_jis_2004")
        return False
    except UnicodeEncodeError:
        pass
    try:
        character.encode("gb2312")
        return True
    except UnicodeEncodeError:
        return False


def simplified_tokens(tokenizer) -> tuple[list[int], list[str]]:
    """Returns the tokens spelling a simplified form Japanese never writes, and what each token of the vocabulary spells."""
    pieces = tokenizer.batch_decode([[token] for token in range(len(tokenizer))])
    return [
        token
        for token, piece in enumerate(pieces)
        if any(simplified_only(character) for character in piece)
    ], pieces


class SimplifiedSuppression(vllm.v1.worker.gpu.sample.logits_processor.LogitsProcessor):
    """Forbids the tokens of simplified_tokens to the requests whose extra_args set suppress_simplified."""

    def __init__(self, vllm_config, req_states):
        tokens, _ = simplified_tokens(
            transformers.AutoTokenizer.from_pretrained(
                vllm_config.model_config.tokenizer
            )
        )
        self.mask = torch.zeros(req_states.vocab_size, dtype=torch.bool)
        self.mask[tokens] = True
        self.mask = self.mask.to(req_states.device)
        self.active = torch.zeros(
            req_states.max_num_reqs, dtype=torch.bool, device=req_states.device
        )

    def add_request(self, req_idx: int, sampling_params: vllm.SamplingParams) -> bool:
        active = (sampling_params.extra_args or {}).get("suppress_simplified", False)
        self.active[req_idx] = active
        return active

    def apply(self, logits: torch.Tensor, ctx) -> torch.Tensor:
        return logits.masked_fill_(
            self.active[ctx.expanded_idx_mapping][:, None]
            & self.mask[None, : logits.shape[1]],
            float("-inf"),
        )


class PaddleocrVlRecognizer(neocr.recognizer.Recognizer):
    def __init__(
        self,
        layout_path: str,
        path: str,
        threshold: float,
        max_new_tokens: int,
        gpu_memory_utilization: float,
        engine: dict[str, typing.Any],
        dtype: torch.dtype,
        device: str,
    ):
        self.layout_processor = transformers.AutoImageProcessor.from_pretrained(
            layout_path
        )
        self.layout_model = (
            transformers.AutoModelForObjectDetection.from_pretrained(layout_path)
            .to(device)
            .eval()
        )
        # A region takes up to the 1,003,520 pixels of preprocessor_config.json, 1,280 tokens of 28 by 28 pixels
        self.llm = vllm.LLM(
            **{
                "model": path,
                "dtype": dtype,
                "max_model_len": max_new_tokens + 2048,
                "gpu_memory_utilization": gpu_memory_utilization,
                "limit_mm_per_prompt": {"image": 1, "video": 0},
                "logits_processors": [SimplifiedSuppression],
                **engine,
            }
        )
        self.tokenizer = self.llm.get_tokenizer()
        tokens, pieces = simplified_tokens(self.tokenizer)
        # The tokenizer spells the characters it has no token for in bytes, which suppressing tokens cannot reach
        self.suppressible = {
            character
            for token in tokens
            for character in pieces[token]
            if simplified_only(character)
        }
        self.threshold = threshold
        self.max_new_tokens = max_new_tokens
        self.device = device

    def generate(
        self,
        regions: list[tuple[PIL.Image.Image, str]],
        suppress_simplified: bool,
        cancelled: threading.Event,
    ) -> list[tuple[str, bool]] | None:
        """Returns what the model reads in each crop with its prompt, and whether it stopped short, or None once cancelled."""
        conversations = []
        for crop, prompt in regions:
            if prompt == PROMPTS["display_formula"]:
                # crop_margin of https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/pipelines/paddleocr_vl/utils.py
                gray = numpy.asarray(crop.convert("L"), dtype=numpy.int32)
                low, high = gray.min(), gray.max()
                if high > low:
                    ys, xs = numpy.nonzero((gray - low) * 255 // (high - low) <= 200)
                    if xs.max() - xs.min() > 1 and ys.max() - ys.min() > 1:
                        crop = crop.crop(
                            (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
                        )
            conversations.append(
                [
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_pil", "image_pil": crop},
                            {"type": "text", "text": prompt},
                        ],
                    }
                ]
            )
        with neocr.telemetry.tracer.start_as_current_span("paddleocr_vl.generate"):
            outputs = neocr.generation.chat(
                self.llm,
                conversations,
                vllm.SamplingParams(
                    temperature=0.0,
                    max_tokens=self.max_new_tokens,
                    repetition_detection=neocr.generation.REPETITION,
                    extra_args={"suppress_simplified": suppress_simplified},
                ),
                cancelled,
            )
        if outputs is None:
            return None
        results = []
        for output in outputs:
            text = output.outputs[0].text
            truncated = output.outputs[0].finish_reason in ("length", "repetition")
            if truncated:
                text = self.tokenizer.decode(
                    neocr.repetition.trim(list(output.outputs[0].token_ids)),
                    skip_special_tokens=True,
                )
            results.append((text.strip(), truncated))
        return results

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
            "paddleocr_vl.recognize_pages"
        ):
            pages = [self.layout(image) for image in images]
            if cancelled.is_set():
                return []
            requests = [
                (p, r)
                for p, regions in enumerate(pages)
                for r, (category, _, _) in enumerate(regions)
                if category not in IMAGE_CATEGORIES
            ]
            contents: list[list[tuple[str, bool]]] = [
                [("", False)] * len(regions) for regions in pages
            ]
            results = self.generate(
                [
                    (pages[p][r][2], PROMPTS.get(pages[p][r][0], "OCR:"))
                    for p, r in requests
                ],
                False,
                cancelled,
            )
            if results is None:
                return []
            for (p, r), result in zip(requests, results, strict=True):
                contents[p][r] = result

            # The model reads some Japanese kanji as their simplified Chinese forms, which a page in kana never holds
            requests = [
                (p, r)
                for p, page in enumerate(contents)
                if any(KANA.search(content) for content, _ in page)
                for r, (content, _) in enumerate(page)
                if self.suppressible.intersection(content)
            ]
            results = self.generate(
                [
                    (pages[p][r][2], PROMPTS.get(pages[p][r][0], "OCR:"))
                    for p, r in requests
                ],
                True,
                cancelled,
            )
            if results is None:
                return []
            for (p, r), result in zip(requests, results, strict=True):
                contents[p][r] = result

            return [
                (
                    [
                        self.block(category, bbox, content)
                        for (category, bbox, _), (content, _) in zip(
                            regions, page, strict=True
                        )
                    ],
                    any(truncated for _, truncated in page),
                    self.name,
                )
                for regions, page in zip(pages, contents, strict=True)
            ]

    def layout(
        self, image: PIL.Image.Image
    ) -> list[tuple[str, tuple[int, int, int, int], PIL.Image.Image]]:
        """Returns the category, box and crop of each region of the page in reading order, text regions read together stacked into one crop."""
        with neocr.telemetry.tracer.start_as_current_span("paddleocr_vl.layout"):
            with torch.inference_mode():
                detected = self.layout_processor.post_process_object_detection(
                    self.layout_model(
                        **self.layout_processor(images=image, return_tensors="pt").to(
                            self.device
                        )
                    ),
                    target_sizes=[(image.height, image.width)],
                    threshold=self.threshold,
                )[0]
            categories = [
                self.layout_model.config.id2label[int(label)]
                for label in detected["labels"]
            ]
            boxes = detected["boxes"].tolist()
            scores = detected["scores"].tolist()

            # https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/models/object_detection/processors.py
            kept = [True] * len(boxes)
            for i in sorted(range(len(boxes)), key=lambda i: -scores[i]):
                if not kept[i]:
                    continue
                for j in range(len(boxes)):
                    if j == i or not kept[j] or scores[j] > scores[i]:
                        continue
                    intersection = overlap(boxes[i], boxes[j])
                    union = area(boxes[i]) + area(boxes[j]) - intersection
                    if intersection / union >= (
                        0.6 if categories[i] == categories[j] else 0.98
                    ):
                        kept[j] = False
            for i in range(len(boxes)):
                kept[i] = kept[i] and not any(
                    kept[j]
                    and j != i
                    and categories[j] in LARGE_CATEGORIES
                    and overlap(boxes[i], boxes[j]) >= 0.9 * area(boxes[i])
                    for j in range(len(boxes))
                )

            # https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/models/layout_analysis/processors.py
            for i in range(len(boxes)):
                kept[i] = kept[i] and categories[i] != "reference"
            remaining = [i for i in range(len(boxes)) if kept[i]]
            for a, i in enumerate(remaining):
                if boxes[i][2] - boxes[i][0] < 6 or boxes[i][3] - boxes[i][1] < 6:
                    kept[i] = False
                for j in remaining[a + 1 :]:
                    if not kept[i] or not kept[j]:
                        continue
                    smaller = min(area(boxes[i]), area(boxes[j]))
                    ratio = overlap(boxes[i], boxes[j]) / smaller if smaller > 0 else 0
                    pair = {categories[i], categories[j]}
                    if "inline_formula" in pair and ratio > 0.5:
                        for k in (i, j):
                            kept[k] = kept[k] and categories[k] != "inline_formula"
                        continue
                    if ratio <= 0.7:
                        continue
                    if (
                        len(pair) > 1
                        and pair & {"image", "table", "seal", "chart"}
                        and (
                            "table" not in pair
                            or pair <= {"table", "image", "seal", "chart"}
                        )
                    ):
                        continue
                    kept[j if area(boxes[i]) >= area(boxes[j]) else i] = False

            indices = [i for i in range(len(boxes)) if kept[i]]
            bboxes = {
                i: (
                    max(0, round(boxes[i][0])),
                    max(0, round(boxes[i][1])),
                    min(image.width, round(boxes[i][2])),
                    min(image.height, round(boxes[i][3])),
                )
                for i in indices
            }

            # merge_blocks of https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/inference/pipelines/paddleocr_vl/utils.py, reading at once the crops of text it stacks
            unmerged = [
                i
                for i in indices
                if categories[i] in IMAGE_CATEGORIES or categories[i] == "table"
            ]
            groups: list[tuple[list[int], list[str]]] = []
            for i in indices:
                if i in unmerged:
                    continue
                if len(groups) == 0:
                    groups.append(([i], []))
                    continue
                p = groups[-1][0][-1]
                a, b = bboxes[p], bboxes[i]
                text = categories[p] == categories[i] == "text"
                left = abs(b[0] - a[0]) <= 5
                right = abs(b[2] - a[2]) <= 5
                union = (
                    min(a[0], b[0]),
                    min(a[1], b[1]),
                    max(a[2], b[2]),
                    max(a[3], b[3]),
                )
                if (
                    text
                    and min(a[2], b[2]) <= max(a[0], b[0])
                    and b[0] > a[2]
                    and b[1] < a[3]
                    and b[0] - a[2] < max(a[2] - a[0], b[2] - b[0]) * 0.3
                ):
                    align = "center"
                elif (
                    text
                    and min(a[2], b[2]) > max(a[0], b[0])
                    and b[3] >= a[1]
                    and abs(b[1] - a[3]) < max(a[3] - a[1], b[3] - b[1]) * 0.5
                    and left != right
                    and any(overlap(union, bboxes[k]) > 0 for k in unmerged)
                ):
                    align = "left" if left else "right"
                else:
                    groups.append(([i], []))
                    continue
                groups[-1][0].append(i)
                groups[-1][1].append(align)
            units: list[tuple[list[int], list[str]]] = []
            for members, aligns in groups:
                if sum(bboxes[i][3] - bboxes[i][1] for i in members) >= 3 * max(
                    bboxes[i][2] - bboxes[i][0] for i in members
                ):
                    units.extend(([i], []) for i in members)
                else:
                    units.append((members, aligns))
            units.extend(([i], []) for i in unmerged)
            # Each stack stands where its first crop stood, followed by the crops of images and tables it spans
            first = {unit[0][0]: unit for unit in units}
            ordered = []
            for i in indices:
                if i in first and first[i] not in ordered:
                    members = first[i][0]
                    ordered.append(first[i])
                    ordered.extend(
                        first[k]
                        for k in indices[
                            indices.index(members[0]) + 1 : indices.index(members[-1])
                        ]
                        if k in unmerged
                    )

            regions = []
            for members, aligns in ordered:
                crops = [image.crop(bboxes[i]) for i in members]
                crop = crops[0]
                for c, align in zip(crops[1:], aligns, strict=True):
                    width = max(crop.width, c.width)
                    stacked = PIL.Image.new(
                        "RGB", (width, crop.height + c.height), "white"
                    )
                    for piece, top in ((crop, 0), (c, crop.height)):
                        margin = width - piece.width
                        stacked.paste(
                            piece,
                            (
                                {"left": 0, "right": margin, "center": margin // 2}[
                                    align
                                ],
                                top,
                            ),
                        )
                    crop = stacked
                category = categories[members[0]]
                bbox = (
                    min(bboxes[i][0] for i in members),
                    min(bboxes[i][1] for i in members),
                    max(bboxes[i][2] for i in members),
                    max(bboxes[i][3] for i in members),
                )
                regions.append((category, bbox, crop))
            return regions

    def block(
        self, category: str, bbox: tuple[int, int, int, int], content: str
    ) -> neocr.model.Block:
        block_format = FORMATS.get(category, "markdown")
        if block_format == "latex":
            content = content.removeprefix("\\[").removesuffix("\\]").strip()
        if category == "table" and OTSL_TAG.search(content):
            rows: list[list[list[str]]] = [[]]
            for piece in OTSL_TAG.split(content):
                if piece == "<nl>":
                    rows.append([])
                elif OTSL_TAG.fullmatch(piece):
                    rows[-1].append([piece, ""])
                elif len(rows[-1]) > 0:
                    rows[-1][-1][1] += piece
            rows = [row for row in rows if len(row) > 0]
            cells = []
            for r, row in enumerate(rows):
                cells.append("<tr>")
                for c, (tag, text) in enumerate(row):
                    if tag not in ("<fcel>", "<ecel>"):
                        continue
                    colspan = 1
                    while c + colspan < len(row) and row[c + colspan][0] in (
                        "<lcel>",
                        "<xcel>",
                    ):
                        colspan += 1
                    rowspan = 1
                    while (
                        r + rowspan < len(rows)
                        and c < len(rows[r + rowspan])
                        and rows[r + rowspan][c][0] in ("<ucel>", "<xcel>")
                    ):
                        rowspan += 1
                    span = (f' colspan="{colspan}"' if colspan > 1 else "") + (
                        f' rowspan="{rowspan}"' if rowspan > 1 else ""
                    )
                    cells.append(f"<td{span}>{html.escape(text.strip())}</td>")
                cells.append("</tr>")
            content = "<table>" + "".join(cells) + "</table>"
            block_format = "html"
        return neocr.model.Block(
            category=category, bbox=bbox, format=block_format, content=content
        )
