import logging
from collections.abc import Iterator

import pytest

from app.config import Settings


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """create_app() replaces the log handlers, so put pytest's back afterwards."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers, root.level = handlers, level


@pytest.fixture
def offline_settings() -> Settings:
    """Settings that point at a port where nothing is listening."""
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://someuser:s3cretpw@127.0.0.1:1/somedb",
        db_connect_timeout_seconds=1,
    )
