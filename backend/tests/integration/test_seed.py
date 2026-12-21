"""The seed command against a real database."""

from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from scripts.seed import main

RunSql = Callable[..., list[Any]]
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("empty_tables")]

AS_OF = ["--as-of", "2026-06-15"]
TABLES = (
    "users",
    "orders",
    "order_items",
    "shipments",
    "documents",
    "document_chunks",
    "support_tickets",
)


def snapshot(run_sql: RunSql) -> dict[str, list[Any]]:
    return {table: run_sql(f"SELECT * FROM {table} ORDER BY id") for table in TABLES}  # noqa: S608


def test_seed_creates_the_demo_data_and_is_repeatable(run_sql: RunSql) -> None:
    assert main(AS_OF) == 0
    first = snapshot(run_sql)
    assert {table: len(rows) for table, rows in first.items()} == {
        "users": 3,
        "orders": 8,
        "order_items": 13,
        "shipments": 6,
        "documents": 4,
        "document_chunks": 17,
        "support_tickets": 2,
    }

    assert main(AS_OF) == 0
    assert snapshot(run_sql) == first


def test_seed_restores_its_rows_and_keeps_everything_else(run_sql: RunSql) -> None:
    assert main(AS_OF) == 0
    first = snapshot(run_sql)

    # Changes that seeding should undo.
    run_sql("UPDATE orders SET status = 'cancelled' WHERE reference = 'ORD-2048'")
    run_sql("UPDATE documents SET active = false WHERE title = 'Returns Policy' AND version = 2")
    run_sql("UPDATE documents SET active = true WHERE title = 'Returns Policy' AND version = 1")
    run_sql(
        "INSERT INTO document_chunks (id, document_id, position, section, chunk_text) "
        "SELECT $1, id, 99, 'Old section', 'Old text' FROM documents WHERE title = 'Store FAQ'",
        uuid4(),
    )
    # Changes that seeding should keep.
    run_sql("UPDATE users SET clerk_user_id = 'user_demo' WHERE email = 'amara.cole@example.com'")
    other_user = uuid4()
    run_sql(
        "INSERT INTO users (id, email, name, role) VALUES ($1, 'x@example.com', 'X', 'customer')",
        other_user,
    )

    assert main(AS_OF) == 0
    after = snapshot(run_sql)
    assert {t: rows for t, rows in after.items() if t != "users"} == {
        t: rows for t, rows in first.items() if t != "users"
    }
    assert run_sql("SELECT email FROM users WHERE clerk_user_id = 'user_demo'") == [
        ("amara.cole@example.com",)
    ]
    assert run_sql("SELECT name FROM users WHERE id = $1", other_user) == [("X",)]


def test_a_conflict_leaves_the_database_unchanged(
    run_sql: RunSql, capsys: pytest.CaptureFixture[str]
) -> None:
    user_id = uuid4()
    run_sql(
        "INSERT INTO users (id, email, name, role) VALUES ($1, 'x@example.com', 'X', 'customer')",
        user_id,
    )
    # Tickets are written last, so every other table is filled before this fails.
    run_sql(
        "INSERT INTO support_tickets "
        "(id, user_id, reference, topic, description, priority, status) "
        "VALUES ($1, $2, 'TCK-1001', 'T', 'D', 'low', 'open')",
        uuid4(),
        user_id,
    )
    before = snapshot(run_sql)

    assert main(AS_OF) == 1
    assert snapshot(run_sql) == before
    output = capsys.readouterr().out
    assert "conflict with the demo data" in output
    assert "@example.com" not in output


def test_missing_tables_are_explained(
    alembic_config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    command.downgrade(alembic_config, "0001")
    assert main(AS_OF) == 1
    assert "alembic upgrade head" in capsys.readouterr().out
