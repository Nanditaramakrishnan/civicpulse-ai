"""Application settings.

Values come from real environment variables first (how Render/Railway inject
them), then fall back to backend/.env for local development.
"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",  # tolerate unrelated keys in .env
    )

    # PostgreSQL
    db_user: str
    db_password: str
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str

    # Auth. SecretStr keeps the key out of logs/reprs.
    jwt_secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # Browser origins allowed to call the API (comma-separated in env).
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default=["http://localhost:5173"],  # Vite dev server
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Load settings once per process. Tests call get_settings.cache_clear()."""
    return Settings()
