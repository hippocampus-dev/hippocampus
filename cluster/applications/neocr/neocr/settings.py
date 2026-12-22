import logging
import sys

import pydantic_settings


class Settings(pydantic_settings.BaseSettings):
    model_config = pydantic_settings.SettingsConfigDict(extra="allow", env_file=".env")

    host: str = "127.0.0.1"
    port: int = 8080
    log_level: str = "info"
    idle_timeout: int = 60 * 60 * 24
    termination_grace_period_seconds: int = 10

    device: str = "cuda"

    config_file: str = "/etc/neocr/config.yaml"
    # config_file names models by paths relative to this, where `make download` puts them
    model_directory: str = "~/.cache/neocr"
    recognizer: str

    max_upload_size: int = 32 * 1024 * 1024
    # Pages rendered and held together to be read at once
    page_batch_size: int = 8
    # https://huggingface.co/lightonai/LightOnOCR-3-4B#rendering-and-preprocessing-tips
    pdf_dpi: int = 400

    @staticmethod
    def is_debug() -> bool:
        return sys.prefix != sys.base_prefix

    def convert_log_level(self) -> int:
        return logging.getLevelName(self.log_level.upper())
