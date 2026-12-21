"""Tests against the PostgreSQL database from compose.yaml.

They fail, rather than skip, when it is unavailable.
"""

import asyncio
import os
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL, make_url

from app.config import ENV_FILE, load_settings
from app.main import create_app

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]


async def fetch_value(url: URL, database: str, query: str, *args: str) -> object:
    connection = await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=database,
        timeout=5,
    )
    try:
        return await connection.fetchval(query, *args)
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
    if not asyncio.run(fetch_value(url, "postgres", exists, name)):
        asyncio.run(fetch_value(url, "postgres", f'CREATE DATABASE "{name}"'))
    monkeypatch.setenv("DATABASE_URL", raw)
    return url


def test_migrations_apply_reverse_and_reapply(test_url: URL) -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    query = "SELECT count(*) FROM pg_extension WHERE extname = 'vector'"

    def vector_installed() -> bool:
        return asyncio.run(fetch_value(test_url, str(test_url.database), query)) == 1

    command.upgrade(config, "head")
    assert vector_installed()
    command.downgrade(config, "base")
    assert not vector_installed()
    command.upgrade(config, "head")
    assert vector_installed()


def test_ready_with_a_real_database(test_url: URL) -> None:
    with TestClient(create_app(load_settings())) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
