"""Rules that the database itself enforces."""

from collections.abc import Callable
from datetime import date
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config

from scripts.seed import main

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("empty_tables")]


def test_models_match_the_migrations(alembic_config: Config) -> None:
    command.check(alembic_config)  # Raises if they differ.


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            "UPDATE documents SET active = true WHERE title = 'Returns Policy'",
            "uq_documents_active_title",
        ),
        (
            "UPDATE orders SET reference = 'ORD-2048' WHERE reference = 'ORD-2049'",
            "uq_orders_reference",
        ),
        ("UPDATE users SET role = 'admin'", "ck_users_role"),
        ("UPDATE orders SET status = 'lost'", "ck_orders_status"),
        ("UPDATE orders SET total = -1", "ck_orders_total"),
        ("UPDATE order_items SET category = 'food'", "ck_order_items_category"),
        ("UPDATE order_items SET item_status = 'lost'", "ck_order_items_item_status"),
        ("UPDATE order_items SET quantity = 0", "ck_order_items_quantity"),
        ("UPDATE order_items SET unit_price = -1", "ck_order_items_unit_price"),
        ("UPDATE shipments SET status = 'lost', delivered_at = NULL", "ck_shipments_status"),
        (
            "UPDATE shipments SET delivered_at = NULL WHERE status = 'delivered'",
            "ck_shipments_delivered_at",
        ),
        ("UPDATE documents SET category = 'other'", "ck_documents_category"),
        ("UPDATE support_tickets SET priority = 'max'", "ck_support_tickets_priority"),
        ("UPDATE support_tickets SET status = 'lost'", "ck_support_tickets_status"),
        ("DELETE FROM users", "fk_orders_user_id_users"),
    ],
)
def test_invalid_changes_are_rejected(
    run_sql: Callable[..., list[Any]], statement: str, constraint: str
) -> None:
    assert main(["--as-of", date(2026, 6, 15).isoformat()]) == 0
    with pytest.raises(asyncpg.IntegrityConstraintViolationError) as caught:
        run_sql(statement)
    assert caught.value.constraint_name == constraint
