import typing

import pydantic

type Dtype = typing.Literal["float32", "bfloat16", "float16"]


class StrictModel(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")


class LightonocrConfiguration(StrictModel):
    name: str
    type: typing.Literal["lightonocr"]
    model: str = "lightonai/LightOnOCR-3-4B"
    # https://huggingface.co/lightonai/LightOnOCR-3-4B#rendering-and-preprocessing-tips
    longest_edge: int = pydantic.Field(2048, gt=0)
    max_new_tokens: int = pydantic.Field(4096, gt=0)
    temperature: float = pydantic.Field(0.2, gt=0)
    top_p: float = pydantic.Field(0.9, gt=0, le=1)
    gpu_memory_utilization: float = pydantic.Field(0.6, gt=0, le=1)
    vllm: dict[str, typing.Any] = {}
    dtype: Dtype = "bfloat16"


class PaddleocrVlConfiguration(StrictModel):
    name: str
    type: typing.Literal["paddleocr-vl"]
    layout_model: str = "PaddlePaddle/PP-DocLayoutV4_safetensors"
    model: str = "PaddlePaddle/PaddleOCR-VL-1.8"
    # https://github.com/PaddlePaddle/PaddleX/blob/develop/paddlex/configs/pipelines/PaddleOCR-VL-1.8.yaml
    threshold: float = pydantic.Field(0.3, ge=0, le=1)
    max_new_tokens: int = pydantic.Field(4096, gt=0)
    gpu_memory_utilization: float = pydantic.Field(0.2, gt=0, le=1)
    vllm: dict[str, typing.Any] = {}
    dtype: Dtype = "bfloat16"


class StockmarkOcrConfiguration(StrictModel):
    name: str
    type: typing.Literal["stockmark-ocr"]
    model: str = "stockmark/Stockmark-OCR"
    # https://huggingface.co/stockmark/Stockmark-OCR#2-recommended-inference-parameters
    max_new_tokens: int = pydantic.Field(8192, gt=0)
    gpu_memory_utilization: float = pydantic.Field(0.25, gt=0, le=1)
    vllm: dict[str, typing.Any] = {}
    dtype: Dtype = "bfloat16"


class FallbackConfiguration(StrictModel):
    name: str
    type: typing.Literal["fallback"]
    # Names the recognizers in recognizers that read a page in turn until one reads it without stopping short
    recognizers: list[str] = pydantic.Field(min_length=2)


class KanaConfiguration(StrictModel):
    name: str
    type: typing.Literal["kana"]
    recognizer: str
    japanese: str
    pattern: str = "[ぁ-ゖァ-ヺ]"
    # The share of the kanji a Japanese page writes in forms only Japanese uses, which OmniDocBench-JASyn puts at a median of 9% against at most 3.8% on the Chinese pages of OmniDocBench
    kanji_share: float = pydantic.Field(0.04, ge=0, le=1)


class FiguresConfiguration(StrictModel):
    name: str
    type: typing.Literal["figures"]
    recognizer: str
    figures: str
    categories: list[str] = ["chart", "image", "figure"]


type RecognizerConfiguration = typing.Annotated[
    LightonocrConfiguration
    | PaddleocrVlConfiguration
    | StockmarkOcrConfiguration
    | FallbackConfiguration
    | KanaConfiguration
    | FiguresConfiguration,
    pydantic.Field(discriminator="type"),
]


class Configuration(StrictModel):
    recognizers: list[RecognizerConfiguration] = pydantic.Field(min_length=1)

    @pydantic.model_validator(mode="after")
    def validate_unique_names(self) -> typing.Self:
        # e2e.sh writes what each recognizer returns to a directory named after it
        names = [recognizer.name for recognizer in self.recognizers]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if len(duplicates) > 0:
            raise ValueError(f"recognizer names must be unique: {duplicates}")
        return self


class Block(pydantic.BaseModel):
    category: str = pydantic.Field(
        description="The label the recognizer that read the page gives the block, from a set of its own"
    )
    bbox: tuple[int, int, int, int] = pydantic.Field(
        description="Left, top, right and bottom in pixels of the page as read, whose size `width` and `height` give"
    )
    format: typing.Literal["markdown", "html", "latex"] = pydantic.Field(
        description="`html` for tables, but for those `paddleocr-vl` writes without OTSL cell tags, and charts with `lightonocr`, `latex` for formulas with `paddleocr-vl` and `stockmark-ocr`, and `markdown` for anything else, the pictures `figures` has its `figures` read taking the format of the one block read in them, or `markdown` where several are joined"
    )
    content: str = pydantic.Field(
        description="What the block reads, or for images a short description with `lightonocr`, and nothing for images, charts and seals with `paddleocr-vl` and for figures with `stockmark-ocr`, but for the blocks of its `categories` that `figures` has its `figures` read"
    )
    continued: bool = pydantic.Field(
        False,
        description="Whether the block continues the one before it, which only `lightonocr` tells",
    )


class Page(pydantic.BaseModel):
    page_number: int = pydantic.Field(
        description="The position of the page from 1, counting neither reduced-resolution copies nor transparency masks in a TIFF"
    )
    recognizer: str = pydantic.Field(
        description="The entry of `config.yaml` of type `lightonocr`, `paddleocr-vl` or `stockmark-ocr` that read the page, reached through any `fallback`, `kana` and `figures` naming it, leaving out with `figures` the one reading its pictures"
    )
    width: int = pydantic.Field(
        description="The width in pixels of the page as read, after its EXIF orientation is applied or as rendered at `PDF_DPI`, or smaller where that would exceed Pillow's `MAX_IMAGE_PIXELS`"
    )
    height: int = pydantic.Field(
        description="The height in pixels of the page as read, after its EXIF orientation is applied or as rendered at `PDF_DPI`, or smaller where that would exceed Pillow's `MAX_IMAGE_PIXELS`"
    )
    blocks: list[Block]
    truncated: bool = pydantic.Field(
        description="Whether generation stopped at `max_new_tokens`, or once it had repeated a run of up to 32 tokens for 256 to 512 tokens, with the repeats dropped, or with `stockmark-ocr` where the blocks it wrote break off before their end, leaving with `lightonocr` its last block cut short and the rest of the page out, with `stockmark-ocr` its last block and the rest of the page out, with `paddleocr-vl` the block of each region where it stopped cut short, with `fallback` the page as its first recognizer read it where every recognizer stopped short, and with `kana` the page as `recognizer` read it where `japanese` stopped short and it did not, while with `figures` the pictures read cut short are not counted"
    )


class Result(pydantic.BaseModel):
    recognizer: str = pydantic.Field(
        description="The entry of `config.yaml` that `RECOGNIZER` names"
    )
    pages: list[Page]
