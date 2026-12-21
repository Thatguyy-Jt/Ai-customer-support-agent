"""Application settings, read from environment variables."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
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
