"""Application settings.

Values come from real environment variables first (how Render/Railway inject
them), then fall back to backend/.env for local development.
"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",  # tolerate unrelated keys in .env
        # Never echo setting values in validation errors: they include secrets
        # (DB password, JWT key, API keys) and startup errors end up in logs.
        hide_input_in_errors=True,
    )

    # Where the app is running. The deployed server must set APP_ENV=production.
    app_env: Literal["development", "test", "production"] = "development"

    # PostgreSQL
    db_user: str
    db_password: str
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str
    # Hosted databases such as Neon only accept SSL: set DB_SSLMODE=require there.
    db_sslmode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] | None = None

    # Auth. SecretStr keeps the key out of logs/reprs.
    jwt_secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # LLM provider for survey analysis. "fake" needs no network or key.
    llm_provider: Literal["fake", "gemini", "ollama", "anthropic"] = "fake"
    # Model name for the chosen provider. Required for gemini and ollama
    # (their available models change often); anthropic defaults to claude-opus-5-5.
    llm_model: str | None = None
    llm_timeout_seconds: float = 300.0
    llm_max_output_tokens: int = 16_000
    # Retries for busy-server errors (HTTP 429/503), with exponential backoff.
    llm_transient_max_retries: int = 3
    llm_transient_base_delay_seconds: float = 2.0
    # Max AI calls per UTC day for officials' analyses (protects free-tier quota
    # and cost). Each stored attempt counts; reused reports don't. Unset = no limit.
    analysis_daily_limit: int | None = Field(default=50, ge=0)
    gemini_api_key: SecretStr | None = None
    ollama_host: str = "http://localhost:11434"
    # Ollama's default context window is small; 300 responses need much more.
    ollama_num_ctx: int = 32_768
    # Read from backend/.env locally (never set system-wide on the dev Mac:
    # Claude Code would pick it up). On a server, a normal env var is fine.
    anthropic_api_key: SecretStr | None = None

    # Guest visitors of the public demo (POST /auth/guest). They answer demo
    # surveys as throwaway citizens; these limits keep that from being abused.
    guest_token_minutes: int = Field(default=120, ge=1)
    guest_accounts_per_ip_per_hour: int = Field(default=3, ge=1)
    guest_accounts_per_day: int = Field(default=300, ge=1)
    visitor_responses_per_day: int = Field(default=100, ge=1)
    visitor_text_max_chars: int = Field(default=500, ge=1)
    # Reset the demo to its seeded state on the first request of each UTC day
    # (services/demo_cleanup.py). The test suite turns it off.
    demo_daily_reset: bool = True
    # Header holding the visitor's real address, set by a proxy the visitor can't
    # bypass. Render sits behind Cloudflare, which always overwrites
    # CF-Connecting-IP; X-Forwarded-For is passed through as sent, so it can be
    # forged. Unset locally: the direct connection address is used.
    client_ip_header: str | None = None

    # Browser origins allowed to call the API (comma-separated in env).
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default=["http://localhost:5173"],  # Vite dev server
    )

    @model_validator(mode="after")
    def no_fake_llm_in_production(self) -> "Settings":
        # The fake provider produces keyword-based placeholder reports. Officials
        # must never see those as real analysis, so production refuses to start.
        if self.app_env == "production" and self.llm_provider == "fake":
            raise ValueError(
                "LLM_PROVIDER=fake is not allowed when APP_ENV=production; "
                "set LLM_PROVIDER to gemini, ollama or anthropic"
            )
        return self

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        # A browser's Origin header never ends with "/", so "https://site.app/"
        # would silently match nothing and every request would fail CORS.
        if isinstance(value, str):
            value = value.split(",")
        if isinstance(value, list):
            return [o.strip().rstrip("/") for o in value if isinstance(o, str) and o.strip().rstrip("/")]
        return value


@lru_cache
def get_settings() -> Settings:
    """Load settings once per process. Tests call get_settings.cache_clear()."""
    return Settings()
