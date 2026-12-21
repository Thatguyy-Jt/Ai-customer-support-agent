"""Seed records and command checks that need no database."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from scripts import seed as seed_module
from scripts.seed_data.records import build_records, split_sections

AS_OF = date(2026, 6, 15)
Tables = dict[str, list[dict[str, Any]]]


@pytest.fixture
def tables() -> Tables:
    return {model.__tablename__: rows for model, rows in build_records(AS_OF)}


def test_records_depend_only_on_the_date() -> None:
    assert build_records(AS_OF) == build_records(AS_OF)
    assert build_records(AS_OF) != build_records(AS_OF + timedelta(days=1))


def test_ids_are_unique_and_emails_are_fictional(tables: Tables) -> None:
    for rows in tables.values():
        assert len({row["id"] for row in rows}) == len(rows)
    assert all(user["email"].endswith("@example.com") for user in tables["users"])
    assert all("clerk_user_id" not in user for user in tables["users"])


def test_totals_and_statuses_agree(tables: Tables) -> None:
    allowed_items = {
        "processing": {"pending"},
        "in_transit": {"shipped"},
        "delivered": {"delivered", "returned"},
        "cancelled": {"cancelled"},
    }
    allowed_shipments: dict[str, list[set[str]]] = {
        "processing": [],
        "in_transit": [{"in_transit", "delayed"}],
        "delivered": [{"delivered"}],
        "cancelled": [],
    }
    now = datetime(AS_OF.year, AS_OF.month, AS_OF.day, tzinfo=UTC)
    for order in tables["orders"]:
        items = [row for row in tables["order_items"] if row["order_id"] == order["id"]]
        shipments = [row for row in tables["shipments"] if row["order_id"] == order["id"]]
        assert items
        assert order["total"] == sum(item["unit_price"] * item["quantity"] for item in items)
        assert {item["item_status"] for item in items} <= allowed_items[order["status"]]

        expected = allowed_shipments[order["status"]]
        assert len(shipments) == len(expected)
        for shipment, statuses in zip(shipments, expected, strict=True):
            assert shipment["status"] in statuses
            if shipment["status"] == "delivered":
                assert order["placed_at"] < shipment["delivered_at"] < now
            else:
                assert shipment["estimated_delivery"] > AS_OF


def test_return_scenarios_have_the_planned_delivery_dates(tables: Tables) -> None:
    references = {order["id"]: order["reference"] for order in tables["orders"]}
    days = {
        references[row["order_id"]]: (AS_OF - row["delivered_at"].date()).days
        for row in tables["shipments"]
        if row["delivered_at"]
    }
    assert days == {"ORD-2031": 10, "ORD-1987": 45, "ORD-2040": 20, "ORD-2035": 12}


def test_split_sections() -> None:
    assert split_sections("## One\n\nFirst.\n\n## Two\nSecond.\n") == [
        ("One", "First."),
        ("Two", "Second."),
    ]


@pytest.mark.parametrize(
    "text", ["", "No heading", "Intro\n## One\nText", "## One\n\n## Two\nText"]
)
def test_split_sections_rejects_malformed_text(text: str) -> None:
    with pytest.raises(ValueError, match="polic"):
        split_sections(text)


def test_seed_refuses_to_run_in_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: object) -> None:
        pytest.fail("must not connect in production")

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:s3cretpw@127.0.0.1:1/db")
    monkeypatch.setattr(seed_module, "create_engine", fail)
    assert seed_module.main([]) == 1
    assert "production" in json.loads(capsys.readouterr().out)["message"]


def test_seed_reports_an_unreachable_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:s3cretpw@127.0.0.1:1/db")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", "1")
    assert seed_module.main([]) == 1
    output = capsys.readouterr().out
    assert "Could not connect" in output
    assert "s3cretpw" not in output
