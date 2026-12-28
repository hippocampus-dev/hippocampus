import logging
import sys
import typing

import pydantic_settings


class Settings(pydantic_settings.BaseSettings):
    model_config = pydantic_settings.SettingsConfigDict(extra="allow", env_file=".env")

    log_level: str = "info"

    benchmark_directory: str = "~/.cache/neocr-benchmark"
    dataset: typing.Literal["omnidocbench", "omnidocbench-jasyn", "jssoda"]
    recognizer: str
    # Reads this many pages chosen by the hash of their names, or every page when unset
    sample: int | None = None
    # Pages handed to the recognizer at once
    batch_size: int = 32
    # Processes OmniDocBench's evaluation matches, renders formulas and compares tables with, each
    workers: int = 8

    config_file: str = "config.yaml"
    model_directory: str = "~/.cache/neocr"
    device: str = "cuda"

    @staticmethod
    def is_debug() -> bool:
        return sys.prefix != sys.base_prefix

    def convert_log_level(self) -> int:
        return logging.getLevelName(self.log_level.upper())
