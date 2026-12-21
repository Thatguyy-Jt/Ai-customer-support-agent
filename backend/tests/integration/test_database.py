"""Migrations and readiness against a real database."""

from collections.abc import Callable
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL

from app.config import load_settings
from app.main import create_app

pytestmark = pytest.mark.integration


def test_migrations_apply_reverse_and_reapply(
    alembic_config: Config, run_sql: Callable[..., list[Any]]
) -> None:
    def vector_installed() -> bool:
        return bool(run_sql("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))

    def tables() -> set[str]:
        rows = run_sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        return {name for (name,) in rows} - {"alembic_version"}

    core_tables = {
        "users",
        "orders",
        "order_items",
        "shipments",
        "documents",
        "document_chunks",
        "support_tickets",
        "conversations",
        "agent_runs",
        "messages",
        "tool_calls",
        "return_requests",
        "pending_actions",
        "audit_events",
    }

    command.upgrade(alembic_config, "head")
    assert vector_installed()
    assert tables() == core_tables

    command.downgrade(alembic_config, "0001")
    assert vector_installed()
    assert tables() == set()

    command.downgrade(alembic_config, "base")
    assert not vector_installed()

    command.upgrade(alembic_config, "head")
    assert vector_installed()
    assert tables() == core_tables


def test_ready_with_a_real_database(test_url: URL) -> None:
    with TestClient(create_app(load_settings())) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
