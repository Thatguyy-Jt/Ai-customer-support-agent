"""Fixtures shared by every kind of test."""

import asyncio
import logging
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy.engine import URL, make_url

from app.config import ENV_FILE, Settings


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Leave out the evals, which cost money, unless "-m evals" is given exactly."""
    if config.option.markexpr != "evals":
        evals = [item for item in items if item.get_closest_marker("evals")]
        if evals:
            config.hook.pytest_deselected(items=evals)
            items[:] = [item for item in items if item not in evals]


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


# Fixtures for tests that use the PostgreSQL database from compose.yaml. The tests
# fail, rather than skip, when it is unavailable.

BACKEND = Path(__file__).resolve().parents[1]
RunSql = Callable[..., list[Any]]


async def fetch(url: URL, database: str, query: str, *args: object) -> list[Any]:
    connection = await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=database,
        timeout=5,
    )
    try:
        return [tuple(row) for row in await connection.fetch(query, *args)]
    finally:
        await connection.close()


@pytest.fixture
def test_url(monkeypatch: pytest.MonkeyPatch) -> URL:
    raw = os.environ.get("TEST_DATABASE_URL") or dotenv_values(ENV_FILE).get("TEST_DATABASE_URL")
    if not raw:
        pytest.fail("Set TEST_DATABASE_URL in .env (see .env.example).")
    url = make_url(raw)
    name = url.database or ""
    # These tests reset the database, so never point them at a real one.
    if not name.endswith("_test") or not name.replace("_", "").isalnum():
        pytest.fail("The TEST_DATABASE_URL database name must end in _test.")

    exists = "SELECT 1 FROM pg_database WHERE datname = $1"
    if not asyncio.run(fetch(url, "postgres", exists, name)):
        asyncio.run(fetch(url, "postgres", f'CREATE DATABASE "{name}"'))
    monkeypatch.setenv("DATABASE_URL", raw)
    monkeypatch.setenv("APP_ENV", "test")
    return url


@pytest.fixture
def alembic_config(test_url: URL) -> Config:
    return Config(str(BACKEND / "alembic.ini"))


@pytest.fixture
def run_sql(test_url: URL) -> RunSql:
    """Run one statement on the test database and return its rows as tuples."""

    def run(query: str, *args: object) -> list[Any]:
        return asyncio.run(fetch(test_url, str(test_url.database), query, *args))

    return run


@pytest.fixture
def empty_tables(alembic_config: Config) -> None:
    """Rebuild the test database with every table present and empty."""
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
