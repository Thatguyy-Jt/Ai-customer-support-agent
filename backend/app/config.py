"""Application settings, read from environment variables."""

from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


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

    # Temporary sign-in for local demos. Clerk replaces it in Phase 7.
    demo_auth_enabled: bool = False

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

    @field_validator("demo_auth_enabled")
    @classmethod
    def forbid_demo_auth_in_production(cls, value: bool, info: ValidationInfo) -> bool:
        # app_env is missing from the data when it is itself invalid.
        if value and info.data.get("app_env") not in ("local", "test"):
            raise ValueError("must be false when APP_ENV is production")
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
