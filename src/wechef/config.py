from pathlib import Path
from typing import Any

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings from the environment and `.env`; read-only once built."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", frozen=True
    )

    data_dir: Path
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    book_title: str = "Mes recettes"

    @field_validator("data_dir")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def ocr_model_dir(self) -> Path:
        """Where the OCR models are downloaded on first use."""
        return self.data_dir / "ocr-models"


def get_settings(**overrides: Any) -> Settings:
    """Settings from the environment and `.env`; `overrides` win (e.g. CLI options)."""
    return Settings(**overrides)
