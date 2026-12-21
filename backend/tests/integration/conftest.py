"""Fixtures for tests against the PostgreSQL database from compose.yaml.

The tests fail, rather than skip, when it is unavailable.
"""

import asyncio
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy.engine import URL, make_url

from app.config import ENV_FILE

BACKEND = Path(__file__).resolve().parents[2]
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
