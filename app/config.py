"""App settings from environment."""

from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    router_model: str = "gpt-4o-mini"
    db_path: Optional[str] = None  # SQLite path; default app/db.py uses data/models.db


def get_settings() -> Settings:
    return Settings()
