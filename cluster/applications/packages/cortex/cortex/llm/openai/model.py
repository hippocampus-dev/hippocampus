import collections.abc
import datetime
import enum

import openai
import typing_extensions

OPENAI_VECTOR_SIZE = 1536


class EmbeddingModel(enum.StrEnum):
    ADA_V2 = "text-embedding-ada-002"
    ADA_V3_SMALL = "text-embedding-3-small"
    ADA_V3_LARGE = "text-embedding-3-large"

    # https://openai.com/pricing
    @property
    def price(self) -> float:
        match self:
            case EmbeddingModel.ADA_V2:
                return 0.0001 / 1000
            case EmbeddingModel.ADA_V3_SMALL:
                return 0.00002 / 1000
            case EmbeddingModel.ADA_V3_LARGE:
                return 0.00013 / 1000
            case _:
                raise ValueError(f"Unknown model: {self}")

    # https://platform.openai.com/docs/guides/embeddings/what-are-embeddings
    @property
    def max_tokens(self) -> int:
        match self:
            case (
                EmbeddingModel.ADA_V2
                | EmbeddingModel.ADA_V3_SMALL
                | EmbeddingModel.ADA_V3_LARGE
            ):
                return 8191
            case _:
                raise ValueError(f"Unknown model: {self}")


class CompletionModel(enum.StrEnum):
    GPT_IMAGE_2_6_SUNBURST = "gpt-image-2.6-sunburst"
    GPT_IMAGE_2_6_FLARE = "gpt-image-2.6-flare"
    GPT_IMAGE_2_5_SUNBURST_ALIAS = "gpt-image-2.5-sunburst"
    GPT_IMAGE_2_5_SUNBURST = "gpt-image-2.5-sunburst-2026-09-08"
    GPT_IMAGE_2_5_FLARE_ALIAS = "gpt-image-2.5-flare"
    GPT_IMAGE_2_5_FLARE = "gpt-image-2.5-flare-2026-09-08"
    GPT_IMAGE_2 = "gpt-image-2"
    GPT_IMAGE_1_5 = "gpt-image-1.5"
    GPT_IMAGE_1 = "gpt-image-1"
    GPT_61_SOL = "gpt-6.1-sol"
    GPT_61_TERRA = "gpt-6.1-terra"
    GPT_63_ASTRA = "gpt-6.3-astra"
    GPT_62_ASTRA = "gpt-6.2-astra"
    GPT_62_SOL = "gpt-6.2-sol"
    GPT_6_ASTRA = "gpt-6-astra"
    GPT_6_SOL = "gpt-6-sol"
    GPT_6_LUNA = "gpt-6-luna"
    GPT_56_ALIAS = "gpt-5.6"
    GPT_56_SOL = "gpt-5.6-sol"
    GPT_56_TERRA = "gpt-5.6-terra"
    GPT_56_LUNA = "gpt-5.6-luna"
    GPT_55_PRO_ALIAS = "gpt-5.5-pro"
    GPT_55_PRO = "gpt-5.5-pro-2026-04-23"
    GPT_55_ALIAS = "gpt-5.5"
    GPT_55 = "gpt-5.5-2026-04-23"
    GPT_54_PRO_ALIAS = "gpt-5.4-pro"
    GPT_54_PRO = "gpt-5.4-pro-2026-03-05"
    GPT_54_ALIAS = "gpt-5.4"
    GPT_54 = "gpt-5.4-2026-03-05"
    GPT_54_MINI_ALIAS = "gpt-5.4-mini"
    GPT_54_MINI = "gpt-5.4-mini-2026-03-17"
    GPT_54_NANO_ALIAS = "gpt-5.4-nano"
    GPT_54_NANO = "gpt-5.4-nano-2026-03-17"
    GPT_52_PRO_ALIAS = "gpt-5.2-pro"
    GPT_52_PRO = "gpt-5.2-pro-2025-12-11"
    GPT_52_ALIAS = "gpt-5.2"
    GPT_52 = "gpt-5.2-2025-12-11"
    GPT_51_ALIAS = "gpt-5.1"
    GPT_51 = "gpt-5.1-2025-11-13"
    GPT_5_ALIAS = "gpt-5"
    GPT_5 = "gpt-5-2025-08-07"
    GPT_5_MINI_ALIAS = "gpt-5-mini"
    GPT_5_MINI = "gpt-5-mini-2025-08-07"
    GPT_5_NANO_ALIAS = "gpt-5-nano"
    GPT_5_NANO = "gpt-5-nano-2025-08-07"
    O4_MINI_ALIAS = "o4-mini"
    O4_MINI = "o4-mini-2025-04-16"
    O3_PRO_ALIAS = "o3-pro"
    O3_PRO = "o3-pro-2025-06-10"
    O3_DEEP_RESEARCH_ALIAS = "o3-deep-research"
    O3_DEEP_RESEARCH = "o3-deep-research-2025-06-26"
    O3_ALIAS = "o3"
    O3 = "o3-2025-04-16"
    O3_MINI_ALIAS = "o3-mini"
    O3_MINI = "o3-mini-2025-01-31"
    O1_PREVIEW_ALIAS = "o1-preview"
    O1_PREVIEW = "o1-preview-2024-09-12"
    O1_ALIAS = "o1"
    O1 = "o1-2024-12-17"
    O1_PRO_ALIAS = "o1-pro"
    O1_PRO = "o1-pro-2025-03-19"
    O1_MINI_ALIAS = "o1-mini"
    O1_MINI = "o1-mini-2024-09-12"
    GPT41_ALIAS = "gpt-4.1"
    GPT41 = "gpt-4.1-2025-04-14"
    GPT41_MINI_ALIAS = "gpt-4.1-mini"
    GPT41_MINI = "gpt-4.1-mini-2025-04-14"
    GPT41_NANO_ALIAS = "gpt-4.1-nano"
    GPT41_NANO = "gpt-4.1-nano-2025-04-14"
    GPT4O_LONG_OUTPUT = "gpt-4o-64k-output-alpha"
    CHATGPT_4O = "chatgpt-4o-latest"
    GPT4O_ALIAS = "gpt-4o"
    GPT4O = "gpt-4o-2024-11-20"
    GPT4O_MINI_ALIAS = "gpt-4o-mini"
    GPT4O_MINI = "gpt-4o-mini-2024-07-18"
    GPT4_TURBO_PREVIEW_ALIAS = "gpt-4-turbo-preview"
    GPT4_TURBO_ALIAS = "gpt-4-turbo"
    GPT4_TURBO = "gpt-4-turbo-2024-04-09"
    GPT4_TURBO_VISION = "gpt-4-1106-vision-preview"
    GPT4 = "gpt-4-0613"
    GPT4_ALIAS = "gpt-4"
    GPT4_32K = "gpt-4-32k-0613"
    GPT4_32K_ALIAS = "gpt-4-32k"
    GPT35_TURBO = "gpt-3.5-turbo-0125"
    GPT35_TURBO_ALIAS = "gpt-3.5-turbo"
    GPT35_TURBO_16K = "gpt-3.5-turbo-16k-0613"
    GPT35_TURBO_16K_ALIAS = "gpt-3.5-turbo-16k"

    # https://platform.openai.com/docs/pricing
    @property
    def prices(self) -> collections.abc.Mapping[str, float]:
        match self:
            # Image input tokens cost $8 per million rather than the text rate: https://developers.openai.com/api/docs/pricing
            case (
                CompletionModel.GPT_IMAGE_2_6_SUNBURST
                | CompletionModel.GPT_IMAGE_2_6_FLARE
                | CompletionModel.GPT_IMAGE_2_5_SUNBURST_ALIAS
                | CompletionModel.GPT_IMAGE_2_5_SUNBURST
                | CompletionModel.GPT_IMAGE_2_5_FLARE_ALIAS
                | CompletionModel.GPT_IMAGE_2_5_FLARE
                | CompletionModel.GPT_IMAGE_2
            ):
                return {
                    "price_per_prompt": 5 / 1000 / 1000,
                    "price_per_completion": 30 / 1000 / 1000,
                }
            # https://openai.com/index/new-chatgpt-images-is-here/
            case CompletionModel.GPT_IMAGE_1_5:
                return {
                    "price_per_prompt": 5 / 1000 / 1000,
                    "price_per_completion": 32 / 1000 / 1000,
                }
            # https://developers.openai.com/api/docs/models/gpt-image-1
            case CompletionModel.GPT_IMAGE_1:
                return {
                    "price_per_prompt": 5 / 1000 / 1000,
                    "price_per_completion": 40 / 1000 / 1000,
                }
            case CompletionModel.GPT_61_SOL | CompletionModel.GPT_6_SOL:
                return {
                    "price_per_prompt": 2 / 1000 / 1000,
                    "price_per_completion": 10 / 1000 / 1000,
                }
            case CompletionModel.GPT_61_TERRA:
                return {
                    "price_per_prompt": 1 / 1000 / 1000,
                    "price_per_completion": 5 / 1000 / 1000,
                }
            case CompletionModel.GPT_63_ASTRA | CompletionModel.GPT_62_ASTRA:
                return {
                    "price_per_prompt": 8 / 1000 / 1000,
                    "price_per_completion": 40 / 1000 / 1000,
                }
            case CompletionModel.GPT_62_SOL:
                return {
                    "price_per_prompt": 2 / 1000 / 1000,
                    "price_per_completion": 10 / 1000 / 1000,
                }
            case CompletionModel.GPT_6_ASTRA:
                return {
                    "price_per_prompt": 10 / 1000 / 1000,
                    "price_per_completion": 50 / 1000 / 1000,
                }
            case CompletionModel.GPT_6_LUNA:
                return {
                    "price_per_prompt": 0.1 / 1000 / 1000,
                    "price_per_completion": 0.5 / 1000 / 1000,
                }
            case CompletionModel.GPT_56_SOL | CompletionModel.GPT_56_ALIAS:
                return {
                    "price_per_prompt": 5 / 1000 / 1000,
                    "price_per_completion": 30 / 1000 / 1000,
                }
            case CompletionModel.GPT_56_TERRA:
                return {
                    "price_per_prompt": 2 / 1000 / 1000,
                    "price_per_completion": 12 / 1000 / 1000,
                }
            case CompletionModel.GPT_56_LUNA:
                return {
                    "price_per_prompt": 0.2 / 1000 / 1000,
                    "price_per_completion": 1.2 / 1000 / 1000,
                }
            case (
                CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
            ):
                return {
                    "price_per_prompt": 30 / 1000 / 1000,
                    "price_per_completion": 180 / 1000 / 1000,
                }
            case CompletionModel.GPT_55 | CompletionModel.GPT_55_ALIAS:
                return {
                    "price_per_prompt": 5 / 1000 / 1000,
                    "price_per_completion": 30 / 1000 / 1000,
                }
            case CompletionModel.GPT_54 | CompletionModel.GPT_54_ALIAS:
                return {
                    "price_per_prompt": 2.5 / 1000 / 1000,
                    "price_per_completion": 15 / 1000 / 1000,
                }
            case CompletionModel.GPT_54_MINI | CompletionModel.GPT_54_MINI_ALIAS:
                return {
                    "price_per_prompt": 0.75 / 1000 / 1000,
                    "price_per_completion": 4.5 / 1000 / 1000,
                }
            case CompletionModel.GPT_54_NANO | CompletionModel.GPT_54_NANO_ALIAS:
                return {
                    "price_per_prompt": 0.2 / 1000 / 1000,
                    "price_per_completion": 1.25 / 1000 / 1000,
                }
            case CompletionModel.GPT_52_PRO | CompletionModel.GPT_52_PRO_ALIAS:
                return {
                    "price_per_prompt": 21 / 1000 / 1000,
                    "price_per_completion": 168 / 1000 / 1000,
                }
            case CompletionModel.GPT_52 | CompletionModel.GPT_52_ALIAS:
                return {
                    "price_per_prompt": 1.75 / 1000 / 1000,
                    "price_per_completion": 14 / 1000 / 1000,
                }
            case (
                CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
            ):
                return {
                    "price_per_prompt": 1.25 / 1000 / 1000,
                    "price_per_completion": 10 / 1000 / 1000,
                }
            case CompletionModel.GPT_5_MINI | CompletionModel.GPT_5_MINI_ALIAS:
                return {
                    "price_per_prompt": 0.25 / 1000 / 1000,
                    "price_per_completion": 2 / 1000 / 1000,
                }
            case CompletionModel.GPT_5_NANO | CompletionModel.GPT_5_NANO_ALIAS:
                return {
                    "price_per_prompt": 0.05 / 1000 / 1000,
                    "price_per_completion": 0.4 / 1000 / 1000,
                }
            case CompletionModel.O3_PRO | CompletionModel.O3_PRO_ALIAS:
                return {
                    "price_per_prompt": 20 / 1000 / 1000,
                    "price_per_completion": 80 / 1000 / 1000,
                }
            case (
                CompletionModel.O3_DEEP_RESEARCH
                | CompletionModel.O3_DEEP_RESEARCH_ALIAS
            ):
                return {
                    "price_per_prompt": 10 / 1000 / 1000,
                    "price_per_completion": 40 / 1000 / 1000,
                }
            case CompletionModel.O3 | CompletionModel.O3_ALIAS:
                return {
                    "price_per_prompt": 2 / 1000 / 1000,
                    "price_per_completion": 8 / 1000 / 1000,
                }
            case (
                CompletionModel.O4_MINI
                | CompletionModel.O4_MINI_ALIAS
                | CompletionModel.O3_MINI
                | CompletionModel.O3_MINI_ALIAS
                | CompletionModel.O1_MINI
                | CompletionModel.O1_MINI_ALIAS
            ):
                return {
                    "price_per_prompt": 1.1 / 1000 / 1000,
                    "price_per_completion": 4.4 / 1000 / 1000,
                }
            case (
                CompletionModel.O1_PREVIEW
                | CompletionModel.O1_PREVIEW_ALIAS
                | CompletionModel.O1
                | CompletionModel.O1_ALIAS
            ):
                return {
                    "price_per_prompt": 15 / 1000 / 1000,
                    "price_per_completion": 60 / 1000 / 1000,
                }
            case CompletionModel.O1_PRO | CompletionModel.O1_PRO_ALIAS:
                return {
                    "price_per_prompt": 150 / 1000 / 1000,
                    "price_per_completion": 600 / 1000 / 1000,
                }
            case CompletionModel.GPT41 | CompletionModel.GPT41_ALIAS:
                return {
                    "price_per_prompt": 2 / 1000 / 1000,
                    "price_per_completion": 8 / 1000 / 1000,
                }
            case CompletionModel.GPT41_MINI | CompletionModel.GPT41_MINI_ALIAS:
                return {
                    "price_per_prompt": 0.4 / 1000 / 1000,
                    "price_per_completion": 1.6 / 1000 / 1000,
                }
            case CompletionModel.GPT41_NANO | CompletionModel.GPT41_NANO_ALIAS:
                return {
                    "price_per_prompt": 0.1 / 1000 / 1000,
                    "price_per_completion": 0.4 / 1000 / 1000,
                }
            case CompletionModel.CHATGPT_4O:
                return {
                    "price_per_prompt": 5 / 1000 / 1000,
                    "price_per_completion": 15 / 1000 / 1000,
                }
            case CompletionModel.GPT4O_LONG_OUTPUT:
                return {
                    "price_per_prompt": 6 / 1000 / 1000,
                    "price_per_completion": 18 / 1000 / 1000,
                }
            case CompletionModel.GPT4O | CompletionModel.GPT4O_ALIAS:
                return {
                    "price_per_prompt": 2.5 / 1000 / 1000,
                    "price_per_completion": 10 / 1000 / 1000,
                }
            case CompletionModel.GPT4O_MINI | CompletionModel.GPT4O_MINI_ALIAS:
                return {
                    "price_per_prompt": 0.15 / 1000 / 1000,
                    "price_per_completion": 0.6 / 1000 / 1000,
                }
            case (
                CompletionModel.GPT4_TURBO_PREVIEW_ALIAS
                | CompletionModel.GPT4_TURBO
                | CompletionModel.GPT4_TURBO_ALIAS
                | CompletionModel.GPT4_TURBO_VISION
            ):
                return {
                    "price_per_prompt": 10 / 1000 / 1000,
                    "price_per_completion": 30 / 1000 / 1000,
                }
            case CompletionModel.GPT4 | CompletionModel.GPT4_ALIAS:
                return {
                    "price_per_prompt": 30 / 1000 / 1000,
                    "price_per_completion": 60 / 1000 / 1000,
                }
            case CompletionModel.GPT4_32K | CompletionModel.GPT4_32K_ALIAS:
                return {
                    "price_per_prompt": 60 / 1000 / 1000,
                    "price_per_completion": 120 / 1000 / 1000,
                }
            case CompletionModel.GPT35_TURBO | CompletionModel.GPT35_TURBO_ALIAS:
                return {
                    "price_per_prompt": 0.5 / 1000 / 1000,
                    "price_per_completion": 1.5 / 1000 / 1000,
                }
            case (
                CompletionModel.GPT35_TURBO_16K | CompletionModel.GPT35_TURBO_16K_ALIAS
            ):
                return {
                    "price_per_prompt": 3 / 1000 / 1000,
                    "price_per_completion": 4 / 1000 / 1000,
                }
            case _:
                raise ValueError(f"Unknown model: {self}")

    # https://developers.openai.com/api/docs/guides/prompt-caching
    @property
    def cached_prompt_ratio(self) -> float:
        match self:
            case (
                CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
            ):
                return 0.05
            case (
                CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_55
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_NANO_ALIAS
                | CompletionModel.GPT_5_NANO
            ):
                return 0.1
            case (
                CompletionModel.GPT_IMAGE_2_6_SUNBURST
                | CompletionModel.GPT_IMAGE_2_6_FLARE
                | CompletionModel.GPT_IMAGE_2_5_SUNBURST_ALIAS
                | CompletionModel.GPT_IMAGE_2_5_SUNBURST
                | CompletionModel.GPT_IMAGE_2_5_FLARE_ALIAS
                | CompletionModel.GPT_IMAGE_2_5_FLARE
                | CompletionModel.GPT_IMAGE_2
                | CompletionModel.GPT_IMAGE_1_5
                | CompletionModel.GPT_IMAGE_1
                | CompletionModel.O3_DEEP_RESEARCH_ALIAS
                | CompletionModel.O3_DEEP_RESEARCH
                | CompletionModel.O3_ALIAS
                | CompletionModel.O3
                | CompletionModel.O4_MINI_ALIAS
                | CompletionModel.O4_MINI
                | CompletionModel.GPT41_ALIAS
                | CompletionModel.GPT41
                | CompletionModel.GPT41_MINI_ALIAS
                | CompletionModel.GPT41_MINI
                | CompletionModel.GPT41_NANO_ALIAS
                | CompletionModel.GPT41_NANO
            ):
                return 0.25
            case (
                CompletionModel.O3_MINI_ALIAS
                | CompletionModel.O3_MINI
                | CompletionModel.O1_PREVIEW_ALIAS
                | CompletionModel.O1_PREVIEW
                | CompletionModel.O1_ALIAS
                | CompletionModel.O1
                | CompletionModel.O1_MINI_ALIAS
                | CompletionModel.O1_MINI
                | CompletionModel.GPT4O_ALIAS
                | CompletionModel.GPT4O
                | CompletionModel.GPT4O_MINI_ALIAS
                | CompletionModel.GPT4O_MINI
            ):
                return 0.5
        return 1

    # https://developers.openai.com/api/docs/guides/prompt-caching
    @property
    def cache_written_prompt_ratio(self) -> float:
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
            ):
                return 1.25
        return 1

    # https://developers.openai.com/api/docs/pricing
    @property
    def long_context_prompt_tokens(self) -> int | None:
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_55
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54
            ):
                return 272_000
        return None

    # https://developers.openai.com/api/docs/pricing
    @property
    def service_tier_ratios(self) -> collections.abc.Mapping[str, float]:
        match self:
            case CompletionModel.GPT_61_SOL | CompletionModel.GPT_6_ASTRA:
                return {"flex": 0.5, "priority": 2, "ultrafast": 6}
            case (
                CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_51
            ):
                return {"flex": 0.5, "priority": 2}
            case CompletionModel.GPT_55_ALIAS | CompletionModel.GPT_55:
                return {"flex": 0.5, "priority": 2.5}
            case (
                CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_54_NANO
            ):
                return {"flex": 0.5}
            # Flex is unavailable on these
            case CompletionModel.GPT_63_ASTRA:
                return {"priority": 2}
            case CompletionModel.GPT_62_ASTRA | CompletionModel.GPT_62_SOL:
                return {
                    "priority": 2,
                    # Promotional Ultrafast pricing ends February 28, 2027 (Pacific time), after which Ultrafast costs 6x Standard
                    "ultrafast": 3
                    if datetime.datetime.now(datetime.UTC)
                    < datetime.datetime(2027, 3, 1, 8, tzinfo=datetime.UTC)
                    else 6,
                }
            case (
                CompletionModel.GPT41_ALIAS
                | CompletionModel.GPT41
                | CompletionModel.GPT41_MINI_ALIAS
                | CompletionModel.GPT41_MINI
            ):
                return {"priority": 1.75}
            case CompletionModel.GPT4O_ALIAS | CompletionModel.GPT4O:
                return {"priority": 1.7}
            case CompletionModel.GPT4O_MINI_ALIAS | CompletionModel.GPT4O_MINI:
                return {"priority": 0.25 / 0.15}
        return {}

    # https://developers.openai.com/api/docs/pricing
    @property
    def service_tier_cached_prompt_prices(self) -> collections.abc.Mapping[str, float]:
        match self:
            case CompletionModel.GPT_54_ALIAS | CompletionModel.GPT_54:
                return {"flex": 0.13 / 1000 / 1000}
        return {}

    def cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int = 0,
        cache_write_tokens: int = 0,
        service_tier: str | None = None,
        cache_write_ttl_12h_tokens: int = 0,
    ) -> float:
        prices = self.prices
        prompt_ratio, completion_ratio = (
            (2, 1.5)
            if self.long_context_prompt_tokens is not None
            and prompt_tokens > self.long_context_prompt_tokens
            else (1, 1)
        )
        service_tier_ratio = self.service_tier_ratios.get(service_tier or "default", 1)
        cached_prompt_price = (
            self.service_tier_cached_prompt_prices.get(service_tier or "default")
            if prompt_ratio == 1
            else None
        ) or (
            service_tier_ratio
            * prompt_ratio
            * prices["price_per_prompt"]
            * self.cached_prompt_ratio
        )
        # Cached and cache-written tokens are part of the prompt tokens, and 12-hour writes are part of the cache-written tokens at twice the 30-minute rate: https://developers.openai.com/api/docs/guides/prompt-caching
        return (
            service_tier_ratio
            * (
                prompt_ratio
                * prices["price_per_prompt"]
                * (
                    prompt_tokens
                    - cached_tokens
                    - cache_write_tokens
                    + (cache_write_tokens + cache_write_ttl_12h_tokens)
                    * self.cache_written_prompt_ratio
                )
                + completion_ratio * prices["price_per_completion"] * completion_tokens
            )
            + cached_tokens * cached_prompt_price
        )

    # https://platform.openai.com/docs/models/gpt-4
    # https://platform.openai.com/docs/models/gpt-3-5
    @property
    def max_tokens(self) -> int:
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_55
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_ALIAS
            ):
                return 1_050_000
            case (
                CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_52_PRO
                | CompletionModel.GPT_52_PRO_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_NANO
                | CompletionModel.GPT_5_NANO_ALIAS
            ):
                return 400000
            case (
                CompletionModel.GPT41
                | CompletionModel.GPT41_ALIAS
                | CompletionModel.GPT41_MINI
                | CompletionModel.GPT41_MINI_ALIAS
                | CompletionModel.GPT41_NANO
                | CompletionModel.GPT41_NANO_ALIAS
            ):
                return 1_047_576
            case (
                CompletionModel.O4_MINI
                | CompletionModel.O4_MINI_ALIAS
                | CompletionModel.O3_PRO
                | CompletionModel.O3_PRO_ALIAS
                | CompletionModel.O3_DEEP_RESEARCH
                | CompletionModel.O3_DEEP_RESEARCH_ALIAS
                | CompletionModel.O3
                | CompletionModel.O3_ALIAS
                | CompletionModel.O3_MINI
                | CompletionModel.O3_MINI_ALIAS
                | CompletionModel.O1_PREVIEW
                | CompletionModel.O1_PREVIEW_ALIAS
                | CompletionModel.O1
                | CompletionModel.O1_ALIAS
                | CompletionModel.O1_PRO
                | CompletionModel.O1_PRO_ALIAS
            ):
                return 200000
            case (
                CompletionModel.O1_MINI
                | CompletionModel.O1_MINI_ALIAS
                | CompletionModel.GPT4O_LONG_OUTPUT
                | CompletionModel.CHATGPT_4O
                | CompletionModel.GPT4O
                | CompletionModel.GPT4O_ALIAS
                | CompletionModel.GPT4O_MINI
                | CompletionModel.GPT4O_MINI_ALIAS
                | CompletionModel.GPT4_TURBO_PREVIEW_ALIAS
                | CompletionModel.GPT4_TURBO
                | CompletionModel.GPT4_TURBO_ALIAS
                | CompletionModel.GPT4_TURBO_VISION
            ):
                return 128000
            case CompletionModel.GPT4 | CompletionModel.GPT4_ALIAS:
                return 8192
            case CompletionModel.GPT4_32K | CompletionModel.GPT4_32K_ALIAS:
                return 32768
            case CompletionModel.GPT35_TURBO | CompletionModel.GPT35_TURBO_ALIAS:
                return 16385
            case (
                CompletionModel.GPT35_TURBO_16K | CompletionModel.GPT35_TURBO_16K_ALIAS
            ):
                return 16385
            case _:
                raise ValueError(f"Unknown model: {self}")

    @property
    def max_completion_tokens(self) -> int | None:
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_55
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_ALIAS
            ):
                return 128000
            case (
                CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_52_PRO
                | CompletionModel.GPT_52_PRO_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_NANO
                | CompletionModel.GPT_5_NANO_ALIAS
            ):
                return 128000
            case (
                CompletionModel.GPT41
                | CompletionModel.GPT41_ALIAS
                | CompletionModel.GPT41_MINI
                | CompletionModel.GPT41_MINI_ALIAS
                | CompletionModel.GPT41_NANO
                | CompletionModel.GPT41_NANO_ALIAS
            ):
                return 32768
            case (
                CompletionModel.O4_MINI
                | CompletionModel.O4_MINI_ALIAS
                | CompletionModel.O3_PRO
                | CompletionModel.O3_PRO_ALIAS
                | CompletionModel.O3_DEEP_RESEARCH
                | CompletionModel.O3_DEEP_RESEARCH_ALIAS
                | CompletionModel.O3
                | CompletionModel.O3_ALIAS
                | CompletionModel.O3_MINI
                | CompletionModel.O3_MINI_ALIAS
                | CompletionModel.O1_PREVIEW
                | CompletionModel.O1_PREVIEW_ALIAS
                | CompletionModel.O1
                | CompletionModel.O1_ALIAS
                | CompletionModel.O1_PRO
                | CompletionModel.O1_PRO_ALIAS
            ):
                return 100000
            case (
                CompletionModel.O1_MINI
                | CompletionModel.O1_MINI_ALIAS
                | CompletionModel.GPT4O_LONG_OUTPUT
            ):
                return 65536
            case (
                CompletionModel.CHATGPT_4O
                | CompletionModel.GPT4O
                | CompletionModel.GPT4O_ALIAS
                | CompletionModel.GPT4O_MINI
                | CompletionModel.GPT4O_MINI_ALIAS
            ):
                return 16384
            case CompletionModel.GPT4 | CompletionModel.GPT4_ALIAS:
                return 8192
            case (
                CompletionModel.GPT4_TURBO_PREVIEW_ALIAS
                | CompletionModel.GPT4_TURBO
                | CompletionModel.GPT4_TURBO_ALIAS
                | CompletionModel.GPT4_TURBO_VISION
                | CompletionModel.GPT35_TURBO
                | CompletionModel.GPT35_TURBO_ALIAS
            ):
                return 4096
            case (
                CompletionModel.GPT4_32K
                | CompletionModel.GPT4_32K_ALIAS
                | CompletionModel.GPT35_TURBO_16K
                | CompletionModel.GPT35_TURBO_16K_ALIAS
            ):
                return None
            case _:
                return None

    @property
    def reasoning_supported(self):
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_52_PRO
                | CompletionModel.GPT_52_PRO_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_NANO
                | CompletionModel.GPT_5_NANO_ALIAS
                | CompletionModel.O4_MINI
                | CompletionModel.O4_MINI_ALIAS
                | CompletionModel.O3_PRO
                | CompletionModel.O3_PRO_ALIAS
                | CompletionModel.O3_DEEP_RESEARCH
                | CompletionModel.O3_DEEP_RESEARCH_ALIAS
                | CompletionModel.O3
                | CompletionModel.O3_ALIAS
                | CompletionModel.O3_MINI
                | CompletionModel.O3_MINI_ALIAS
                | CompletionModel.O1_PREVIEW
                | CompletionModel.O1_PREVIEW_ALIAS
                | CompletionModel.O1
                | CompletionModel.O1_ALIAS
                | CompletionModel.O1_PRO
                | CompletionModel.O1_PRO_ALIAS
            ):
                return True
            case _:
                return False

    # https://developers.openai.com/api/docs/guides/migrate-to-responses
    def forced_reasoning_effort(
        self,
        reasoning_effort: openai.types.chat.ChatCompletionReasoningEffort | None,
        reasoning_disallowed: bool,
    ) -> openai.types.chat.ChatCompletionReasoningEffort | openai._types.NotGiven:
        if self.reasoning_supported and reasoning_effort is not None:
            return reasoning_effort
        match self:
            case (
                CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_54_NANO_ALIAS
            ):
                if reasoning_disallowed:
                    return "none"
                if reasoning_effort is not None:
                    return reasoning_effort
                return openai._types.NOT_GIVEN
            case _:
                return openai._types.NOT_GIVEN

    @property
    def verbosity_supported(self):
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_NANO
                | CompletionModel.GPT_5_NANO_ALIAS
            ):
                return True
            case _:
                return False

    @property
    def tools_supported(self):
        return self not in [
            CompletionModel.GPT_61_SOL,
            CompletionModel.GPT_61_TERRA,
            CompletionModel.GPT_63_ASTRA,
            CompletionModel.GPT_62_ASTRA,
            CompletionModel.GPT_62_SOL,
            CompletionModel.GPT_6_ASTRA,
            CompletionModel.CHATGPT_4O,
            CompletionModel.GPT4_TURBO_VISION,
        ]

    @property
    def stream_supported(self):
        return self not in [
            CompletionModel.O3_PRO,
            CompletionModel.O3_PRO_ALIAS,
            CompletionModel.O3_DEEP_RESEARCH,
            CompletionModel.O3_DEEP_RESEARCH_ALIAS,
            CompletionModel.O3,
            CompletionModel.O3_ALIAS,
            CompletionModel.O1_PRO,
            CompletionModel.O1_PRO_ALIAS,
        ]

    @property
    def image_url_supported(self):
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_55
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_52_PRO
                | CompletionModel.GPT_52_PRO_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_NANO
                | CompletionModel.GPT_5_NANO_ALIAS
                | CompletionModel.GPT41
                | CompletionModel.GPT41_ALIAS
                | CompletionModel.GPT41_MINI
                | CompletionModel.GPT41_MINI_ALIAS
                | CompletionModel.GPT41_NANO
                | CompletionModel.GPT41_NANO_ALIAS
                | CompletionModel.CHATGPT_4O
                | CompletionModel.GPT4O
                | CompletionModel.GPT4O_ALIAS
                | CompletionModel.GPT4O_MINI
                | CompletionModel.GPT4O_MINI_ALIAS
                | CompletionModel.GPT4_TURBO
                | CompletionModel.GPT4_TURBO_ALIAS
                | CompletionModel.GPT4_TURBO_VISION
            ):
                return True
            case _:
                return False

    # https://platform.openai.com/docs/guides/vision
    @property
    def limit_size_of_image(self) -> int:
        match self:
            case (
                CompletionModel.GPT_61_SOL
                | CompletionModel.GPT_61_TERRA
                | CompletionModel.GPT_63_ASTRA
                | CompletionModel.GPT_62_ASTRA
                | CompletionModel.GPT_62_SOL
                | CompletionModel.GPT_6_ASTRA
                | CompletionModel.GPT_6_SOL
                | CompletionModel.GPT_6_LUNA
                | CompletionModel.GPT_56_ALIAS
                | CompletionModel.GPT_56_SOL
                | CompletionModel.GPT_56_TERRA
                | CompletionModel.GPT_56_LUNA
                | CompletionModel.GPT_55_PRO
                | CompletionModel.GPT_55_PRO_ALIAS
                | CompletionModel.GPT_55
                | CompletionModel.GPT_55_ALIAS
                | CompletionModel.GPT_54_PRO
                | CompletionModel.GPT_54_PRO_ALIAS
                | CompletionModel.GPT_54
                | CompletionModel.GPT_54_ALIAS
                | CompletionModel.GPT_54_MINI
                | CompletionModel.GPT_54_MINI_ALIAS
                | CompletionModel.GPT_54_NANO
                | CompletionModel.GPT_54_NANO_ALIAS
                | CompletionModel.GPT_52_PRO
                | CompletionModel.GPT_52_PRO_ALIAS
                | CompletionModel.GPT_52
                | CompletionModel.GPT_52_ALIAS
                | CompletionModel.GPT_51
                | CompletionModel.GPT_51_ALIAS
                | CompletionModel.GPT_5
                | CompletionModel.GPT_5_ALIAS
                | CompletionModel.GPT_5_MINI
                | CompletionModel.GPT_5_MINI_ALIAS
                | CompletionModel.GPT_5_NANO
                | CompletionModel.GPT_5_NANO_ALIAS
                | CompletionModel.GPT41
                | CompletionModel.GPT41_ALIAS
                | CompletionModel.GPT41_MINI
                | CompletionModel.GPT41_MINI_ALIAS
                | CompletionModel.GPT41_NANO
                | CompletionModel.GPT41_NANO_ALIAS
                | CompletionModel.CHATGPT_4O
                | CompletionModel.GPT4O
                | CompletionModel.GPT4O_ALIAS
                | CompletionModel.GPT4O_MINI
                | CompletionModel.GPT4O_MINI_ALIAS
                | CompletionModel.GPT4_TURBO
                | CompletionModel.GPT4_TURBO_ALIAS
                | CompletionModel.GPT4_TURBO_VISION
            ):
                return 20971520
            case _:
                raise ValueError(f"{self} does not support image")

    @classmethod
    def model_options(cls) -> collections.abc.Sequence[str]:
        return [
            cls.GPT_6_SOL,
            cls.GPT_6_LUNA,
            cls.GPT_56_ALIAS,
            cls.GPT_56_TERRA,
            cls.GPT_56_LUNA,
            cls.GPT_55_ALIAS,
            cls.GPT_54_ALIAS,
            cls.GPT_54_MINI_ALIAS,
            cls.GPT_52_ALIAS,
            cls.GPT_51_ALIAS,
            cls.GPT_5_ALIAS,
            cls.GPT_5_MINI_ALIAS,
            cls.GPT_5_NANO_ALIAS,
            cls.O4_MINI_ALIAS,
            cls.O3_ALIAS,
            cls.O3_MINI_ALIAS,
            cls.O1_ALIAS,
            cls.GPT41_ALIAS,
            cls.GPT41_MINI_ALIAS,
            cls.GPT41_NANO_ALIAS,
            cls.GPT4O_ALIAS,
        ]


class ImageModel(enum.StrEnum):
    Low15_1024x1024 = "low15-1024x1024"
    Low15_1024x1536 = "low15-1024x1536"
    Low15_1536x1024 = "low15-1536x1024"
    Medium15_1024x1024 = "medium15-1024x1024"
    Medium15_1024x1536 = "medium15-1024x1536"
    Medium15_1536x1024 = "medium15-1536x1024"
    High15_1024x1024 = "high15-1024x1024"
    High15_1024x1536 = "high15-1024x1536"
    High15_1536x1024 = "high15-1536x1024"
    Low1024x1024 = "low-1024x1024"
    Low1024x1536 = "low-1024x1536"
    Low1536x1024 = "low-1536x1024"
    Medium1024x1024 = "medium-1024x1024"
    Medium1024x1536 = "medium-1024x1536"
    Medium1536x1024 = "medium-1536x1024"
    High1024x1024 = "high-1024x1024"
    High1024x1536 = "high-1024x1536"
    High1536x1024 = "high-1536x1024"
    Standard1024x1024 = "standard-1024x1024"
    Standard1024x1792 = "standard-1024x1792"
    Standard1792x1024 = "standard-1792x1024"
    HD1024x1024 = "hd-1024x1024"
    HD1024x1792 = "hd-1024x1792"
    HD1792x1024 = "hd-1792x1024"
    x1024 = "1024x1024"
    x512 = "512x512"
    x256 = "256x256"

    # https://openai.com/pricing
    @property
    def price(self) -> float:
        match self:
            case (
                ImageModel.Low15_1024x1024
                | ImageModel.Low15_1024x1536
                | ImageModel.Low15_1536x1024
                | ImageModel.Medium15_1024x1024
                | ImageModel.Medium15_1024x1536
                | ImageModel.Medium15_1536x1024
                | ImageModel.High15_1024x1024
                | ImageModel.High15_1024x1536
                | ImageModel.High15_1536x1024
            ):
                return 0
            case ImageModel.Low1024x1024:
                return 0.011
            case ImageModel.Low1024x1536 | ImageModel.Low1536x1024:
                return 0.016
            case ImageModel.Medium1024x1024:
                return 0.042
            case ImageModel.Medium1024x1536 | ImageModel.Medium1536x1024:
                return 0.063
            case ImageModel.High1024x1024:
                return 0.167
            case ImageModel.High1024x1536 | ImageModel.High1536x1024:
                return 0.25
            case ImageModel.Standard1024x1024:
                return 0.040
            case ImageModel.Standard1024x1792 | ImageModel.Standard1792x1024:
                return 0.080
            case ImageModel.HD1024x1024:
                return 0.080
            case ImageModel.HD1024x1792 | ImageModel.HD1792x1024:
                return 0.120
            case ImageModel.x1024:
                return 0.020
            case ImageModel.x512:
                return 0.018
            case ImageModel.x256:
                return 0.016
        raise ValueError(f"Unknown model: {self}")

    @property
    def model_name(
        self,
    ) -> typing_extensions.Literal[
        "gpt-image-1.5", "gpt-image-1", "dall-e-3", "dall-e-2"
    ]:
        match self:
            case (
                ImageModel.Low15_1024x1024
                | ImageModel.Low15_1024x1536
                | ImageModel.Low15_1536x1024
                | ImageModel.Medium15_1024x1024
                | ImageModel.Medium15_1024x1536
                | ImageModel.Medium15_1536x1024
                | ImageModel.High15_1024x1024
                | ImageModel.High15_1024x1536
                | ImageModel.High15_1536x1024
            ):
                return "gpt-image-1.5"
            case (
                ImageModel.Low1024x1024
                | ImageModel.Low1024x1536
                | ImageModel.Low1536x1024
                | ImageModel.Medium1024x1024
                | ImageModel.Medium1024x1536
                | ImageModel.Medium1536x1024
                | ImageModel.High1024x1024
                | ImageModel.High1024x1536
                | ImageModel.High1536x1024
            ):
                return "gpt-image-1"
            case (
                ImageModel.Standard1024x1024
                | ImageModel.Standard1024x1792
                | ImageModel.Standard1792x1024
                | ImageModel.HD1024x1024
                | ImageModel.HD1024x1792
                | ImageModel.HD1792x1024
            ):
                return "dall-e-3"
            case ImageModel.x1024 | ImageModel.x512 | ImageModel.x256:
                return "dall-e-2"
        raise ValueError(f"Unknown model: {self}")

    @property
    def quality(
        self,
    ) -> typing_extensions.Literal["standard", "hd", "low", "medium", "high"]:
        match self:
            case (
                ImageModel.Standard1024x1024
                | ImageModel.Standard1024x1792
                | ImageModel.Standard1792x1024
                | ImageModel.x1024
                | ImageModel.x512
                | ImageModel.x256
            ):
                return "standard"
            case (
                ImageModel.HD1024x1024 | ImageModel.HD1024x1792 | ImageModel.HD1792x1024
            ):
                return "hd"
            case (
                ImageModel.Low15_1024x1024
                | ImageModel.Low15_1024x1536
                | ImageModel.Low15_1536x1024
                | ImageModel.Low1024x1024
                | ImageModel.Low1024x1536
                | ImageModel.Low1536x1024
            ):
                return "low"
            case (
                ImageModel.Medium15_1024x1024
                | ImageModel.Medium15_1024x1536
                | ImageModel.Medium15_1536x1024
                | ImageModel.Medium1024x1024
                | ImageModel.Medium1024x1536
                | ImageModel.Medium1536x1024
            ):
                return "medium"
            case (
                ImageModel.High15_1024x1024
                | ImageModel.High15_1024x1536
                | ImageModel.High15_1536x1024
                | ImageModel.High1024x1024
                | ImageModel.High1024x1536
                | ImageModel.High1536x1024
            ):
                return "high"
        raise ValueError(f"Unknown model: {self}")

    @property
    def resolution(
        self,
    ) -> typing_extensions.Literal[
        "1024x1024",
        "1024x1536",
        "1536x1024",
        "1024x1792",
        "1792x1024",
        "512x512",
        "256x256",
    ]:
        match self:
            case (
                ImageModel.Low15_1024x1024
                | ImageModel.Medium15_1024x1024
                | ImageModel.High15_1024x1024
                | ImageModel.Low1024x1024
                | ImageModel.Medium1024x1024
                | ImageModel.High1024x1024
                | ImageModel.Standard1024x1024
                | ImageModel.HD1024x1024
                | ImageModel.x1024
            ):
                return "1024x1024"
            case (
                ImageModel.Low15_1024x1536
                | ImageModel.Medium15_1024x1536
                | ImageModel.High15_1024x1536
                | ImageModel.Low1024x1536
                | ImageModel.Medium1024x1536
                | ImageModel.High1024x1536
            ):
                return "1024x1536"
            case (
                ImageModel.Low15_1536x1024
                | ImageModel.Medium15_1536x1024
                | ImageModel.High15_1536x1024
                | ImageModel.Low1536x1024
                | ImageModel.Medium1536x1024
                | ImageModel.High1536x1024
            ):
                return "1536x1024"
            case ImageModel.Standard1024x1792 | ImageModel.HD1024x1792:
                return "1024x1792"
            case ImageModel.Standard1792x1024 | ImageModel.HD1792x1024:
                return "1792x1024"
            case ImageModel.x512:
                return "512x512"
            case ImageModel.x256:
                return "256x256"
        raise ValueError(f"Unknown model: {self}")


class AudioModel(enum.StrEnum):
    Whisper1 = "whisper-1"
    TTS1 = "tts-1"
    TTSHD1 = "tts-1-hd"

    # https://openai.com/pricing
    @property
    def price(self) -> float:
        match self:
            case AudioModel.Whisper1:
                return 0.006 / 60
            case AudioModel.TTS1:
                return 0.015 / 1000
            case AudioModel.TTSHD1:
                return 0.030 / 1000
        raise ValueError(f"Unknown model: {self}")


class RealtimeModel(enum.StrEnum):
    GPT_REALTIME_MINI = "gpt-realtime-mini"
    GPT_REALTIME_TRANSLATE = "gpt-realtime-translate"

    # https://developers.openai.com/api/docs/pricing
    @property
    def prices(self) -> collections.abc.Mapping[str, float]:
        match self:
            case RealtimeModel.GPT_REALTIME_MINI:
                return {
                    "price_per_text_input": 0.6 / 1000 / 1000,
                    "price_per_cached_text_input": 0.06 / 1000 / 1000,
                    "price_per_audio_input": 10 / 1000 / 1000,
                    "price_per_cached_audio_input": 0.3 / 1000 / 1000,
                    "price_per_image_input": 0.8 / 1000 / 1000,
                    "price_per_cached_image_input": 0.08 / 1000 / 1000,
                    "price_per_text_output": 2.4 / 1000 / 1000,
                    "price_per_audio_output": 20 / 1000 / 1000,
                }
            case RealtimeModel.GPT_REALTIME_TRANSLATE:
                return {"price_per_second": 0.034 / 60}
        raise ValueError(f"Unknown model: {self}")


class TranscriptionModel(enum.StrEnum):
    GPT_TRANSCRIBE = "gpt-transcribe"
    GPT_LIVE_TRANSCRIBE = "gpt-live-transcribe"
    GPT_4O_TRANSCRIBE = "gpt-4o-transcribe"
    GPT_4O_TRANSCRIBE_DIARIZE = "gpt-4o-transcribe-diarize"
    GPT_4O_MINI_TRANSCRIBE = "gpt-4o-mini-transcribe"
    GPT_4O_MINI_TRANSCRIBE_20251215 = "gpt-4o-mini-transcribe-2025-12-15"
    WHISPER_1 = "whisper-1"
    GPT_REALTIME_WHISPER = "gpt-realtime-whisper"

    # https://developers.openai.com/api/docs/pricing
    @property
    def prices(self) -> collections.abc.Mapping[str, float]:
        match self:
            case TranscriptionModel.GPT_TRANSCRIBE:
                return {"price_per_second": 0.0045 / 60}
            case (
                TranscriptionModel.GPT_LIVE_TRANSCRIBE
                | TranscriptionModel.GPT_REALTIME_WHISPER
            ):
                return {"price_per_second": 0.017 / 60}
            case (
                TranscriptionModel.GPT_4O_TRANSCRIBE
                | TranscriptionModel.GPT_4O_TRANSCRIBE_DIARIZE
            ):
                return {
                    "price_per_audio_input": 6 / 1000 / 1000,
                    "price_per_text_input": 2.5 / 1000 / 1000,
                    "price_per_text_output": 10 / 1000 / 1000,
                    "price_per_second": 0.006 / 60,
                }
            case (
                TranscriptionModel.GPT_4O_MINI_TRANSCRIBE
                | TranscriptionModel.GPT_4O_MINI_TRANSCRIBE_20251215
            ):
                return {
                    "price_per_audio_input": 3 / 1000 / 1000,
                    "price_per_text_input": 1.25 / 1000 / 1000,
                    "price_per_text_output": 5 / 1000 / 1000,
                    "price_per_second": 0.003 / 60,
                }
            case TranscriptionModel.WHISPER_1:
                return {"price_per_second": 0.006 / 60}
        raise ValueError(f"Unknown model: {self}")
