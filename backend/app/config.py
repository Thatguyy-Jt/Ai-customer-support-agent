"""Application settings, read from environment variables."""

import re
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
# A scheme, host, and optional port, with nothing after them. No wildcards.
ORIGIN = re.compile(r"https?://[a-z0-9.-]+(:[0-9]{1,5})?")


class ConfigurationError(RuntimeError):
    """Settings are missing or invalid. The message never contains their values."""


class Settings(BaseSettings):
    # The shared .env also holds variables for Compose and the tests.
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    app_env: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: SecretStr
    db_connect_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    tool_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    # Clerk's Frontend API URL. Nobody can sign in without it.
    clerk_issuer: str | None = None
    # Sites that may call the API from a browser and whose sign-ins are accepted.
    allowed_origins: Annotated[tuple[str, ...], NoDecode] = ("http://localhost:3000",)

    # Chat is unavailable without a key, but the rest of the API works.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high"] = "low"
    anthropic_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    # Limits for one agent run.
    agent_max_output_tokens: int = Field(default=4096, ge=256, le=16000)
    agent_max_steps: int = Field(default=5, ge=1, le=20)
    agent_max_tool_calls: int = Field(default=8, ge=1, le=50)
    agent_max_total_tokens: int = Field(default=50_000, ge=1000)
    agent_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    agent_history_messages: int = Field(default=20, ge=1, le=100)
    action_expiry_minutes: int = Field(default=30, ge=1, le=1440)
    chat_messages_per_hour: int = Field(default=30, ge=1)

    # US dollars per million tokens, for cost estimates. These match claude-opus-5-5.
    price_input_per_mtok: Decimal = Field(default=Decimal("4"), ge=0)
    price_output_per_mtok: Decimal = Field(default=Decimal("20"), ge=0)
    price_cache_read_per_mtok: Decimal = Field(default=Decimal("0.20"), ge=0)
    price_cache_write_per_mtok: Decimal = Field(default=Decimal("5"), ge=0)

    @field_validator("anthropic_api_key")
    @classmethod
    def treat_blank_key_as_missing(cls, value: SecretStr | None) -> SecretStr | None:
        return value if value and value.get_secret_value().strip() else None

    @field_validator("clerk_issuer")
    @classmethod
    def check_issuer(cls, value: str | None) -> str | None:
        value = (value or "").strip().rstrip("/")
        if value and not (ORIGIN.fullmatch(value) and value.startswith("https://")):
            raise ValueError("must look like https://your-app.clerk.accounts.dev")
        return value or None

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        return tuple(part.strip().rstrip("/") for part in value.split(",") if part.strip())

    @field_validator("allowed_origins")
    @classmethod
    def check_origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value or not all(ORIGIN.fullmatch(origin) for origin in value):
            raise ValueError("must be site addresses such as http://localhost:3000")
        return value

    @field_validator("database_url")
    @classmethod
    def require_asyncpg(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("not a valid database URL") from None
        if url.drivername != "postgresql+asyncpg":
            raise ValueError("must start with postgresql+asyncpg://")
        return value


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']).upper()}: {error['msg']}"
            for error in exc.errors(include_input=False, include_context=False)
        )
    # Raised outside the handler so the original error, which holds the
    # submitted values, is not attached to this one.
    raise ConfigurationError(f"Invalid configuration. {problems}")
