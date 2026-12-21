"""The real tools against seeded data."""

import asyncio
import json
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import load_settings
from app.db import Database
from app.schemas.tools import OrderStatusInput
from app.security.identity import Caller
from app.tools.definitions import TOOLS, Tool
from app.tools.registry import ToolRegistry
from scripts import run_tool as command
from scripts.seed import main as seed
from scripts.seed_data.records import AMARA, DANIEL, SAM, seed_id

pytestmark = pytest.mark.integration

AS_OF = date(2026, 6, 15)
Call = Callable[[str, str, dict[str, Any]], dict[str, Any]]
RunSql = Callable[..., list[Any]]


@pytest.fixture
def call(empty_tables: None) -> Call:
    """Run a tool as a seeded user and return its JSON result."""
    assert seed(["--as-of", AS_OF.isoformat()]) == 0

    def run(email: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async def go() -> dict[str, Any]:
            database = Database(load_settings())
            try:
                role = "operator" if email == SAM else "customer"
                caller = Caller(user_id=seed_id("user", email), role=role)
                result = await ToolRegistry(database.sessions, 5).run(name, arguments, caller)
                return result.model_dump(mode="json")
            finally:
                await database.dispose()

        return asyncio.run(go())

    return run


def order(call: Call, email: str, reference: str) -> dict[str, Any]:
    return call(email, "get_order_status", {"order_reference": reference})


def ticket(call: Call, email: str, reference: str) -> dict[str, Any]:
    return call(email, "get_ticket_status", {"ticket_reference": reference})


def search(call: Call, query: str, category: str | None = None) -> list[dict[str, Any]]:
    result = call(AMARA, "search_support_policy", {"query": query, "category": category})
    assert result["ok"] is True
    assert result["source"] == "policy_documents"
    passages: list[dict[str, Any]] = result["passages"]
    return passages


def test_customers_can_read_their_own_orders(call: Call) -> None:
    result = order(call, AMARA, "ord-2048")
    assert result["ok"] is True
    assert result["source"] == "order_service"
    assert result["as_of"].endswith("Z")
    details = result["order"]
    assert (details["reference"], details["status"]) == ("ORD-2048", "in_transit")
    assert (details["total"], details["currency"]) == ("80.50", "USD")
    assert [(item["name"], item["quantity"]) for item in details["items"]] == [
        ("Wool Scarf", 1),
        ("Ceramic Planter", 2),
    ]
    assert details["items"][0]["id"] == str(seed_id("item", "ORD-2048:APP-204"))
    assert details["shipments"] == [
        {
            "carrier": "Northwind Parcel",
            "tracking_ref": "NWP-700248",
            "status": "in_transit",
            "estimated_delivery": (AS_OF + timedelta(days=3)).isoformat(),
            "delivered_at": None,
        }
    ]

    assert order(call, DANIEL, "ORD-2049")["order"]["shipments"][0]["status"] == "delayed"
    assert order(call, AMARA, "ORD-2052")["order"]["shipments"] == []


def test_other_customers_records_look_like_missing_ones(call: Call) -> None:
    missing_order = order(call, DANIEL, "ORD-9999")
    assert missing_order["error"]["code"] == "not_found"
    missing_ticket = ticket(call, AMARA, "TCK-9999")
    assert missing_ticket["error"]["code"] == "not_found"

    assert order(call, DANIEL, "ORD-2048") == missing_order
    assert order(call, SAM, "ORD-2048") == missing_order
    assert ticket(call, AMARA, "TCK-1002") == missing_ticket
    assert ticket(call, SAM, "TCK-1002") == missing_ticket


def test_customers_can_read_their_own_tickets(call: Call) -> None:
    result = ticket(call, DANIEL, "TCK-1002")
    assert result["source"] == "ticket_service"
    assert set(result["ticket"]) == {"reference", "topic", "status", "created_at"}
    assert result["ticket"]["status"] == "in_progress"


def test_policy_search_finds_the_right_sections(call: Call) -> None:
    expected = {
        "can I return a gift card": "Items that cannot be returned",
        "my parcel never arrived": "Lost or missing parcels",
        "item arrived broken": "Damaged or incorrect items",
    }
    for query, section in expected.items():
        passages = search(call, query)
        assert passages[0]["section"] == section
        assert passages[0]["text"]
        assert len(passages) <= 3
    assert {p["document"] for p in search(call, "order delivery", "shipping")} == {
        "Shipping Policy"
    }


def test_policy_search_uses_only_policies_in_effect(call: Call, run_sql: RunSql) -> None:
    passages = search(call, "return window items condition packaging", "returns")
    assert {p["version"] for p in passages} == {2}
    assert not any("60 days" in p["text"] for p in passages)

    assert search(call, "tracking")
    run_sql(
        "UPDATE documents SET effective_from = $1 WHERE title = 'Shipping Policy'",
        date(2999, 1, 1),
    )
    assert search(call, "tracking", "shipping") == []


@pytest.mark.parametrize(
    "query",
    [
        "is there a student discount",
        "what is the",
        "!!! & | ( ) :* <-> '",
        "'; DROP TABLE documents; --",
        "\\ %s $1 :query \x00",
    ],
)
def test_odd_searches_are_safe(call: Call, run_sql: RunSql, query: str) -> None:
    assert isinstance(search(call, query), list)
    assert run_sql("SELECT count(*) FROM documents") == [(4,)]


def test_searches_without_a_match_are_empty(call: Call) -> None:
    assert search(call, "is there a student discount") == []
    assert search(call, "what is the") == []


def test_a_timeout_does_not_break_later_calls(call: Call) -> None:
    async def slow(session: AsyncSession, caller: Caller, arguments: Any) -> None:
        await session.execute(text("SELECT pg_sleep(30)"))

    async def go() -> list[dict[str, Any]]:
        database = Database(load_settings())
        try:
            tools = [Tool("slow", "Slow.", OrderStatusInput, slow), *TOOLS]
            registry = ToolRegistry(database.sessions, 1, tools)
            caller = Caller(user_id=seed_id("user", AMARA), role="customer")
            arguments = {"order_reference": "ORD-2048"}
            return [
                (await registry.run(name, arguments, caller)).model_dump(mode="json")
                for name in ("slow", "get_order_status")
            ]
        finally:
            await database.dispose()

    first, second = asyncio.run(go())
    assert first["error"]["code"] == "timeout"
    assert second["ok"] is True


def test_the_local_command_prints_only_json(call: Call, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    arguments = ["get_order_status", '{"order_reference": "ORD-2048"}']
    assert command.main(["--as", AMARA, *arguments]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["order"]["reference"] == "ORD-2048"
    assert "Tool call" in captured.err
    assert "ORD-2048" not in captured.err
    assert AMARA not in captured.err

    assert command.main(["--as", DANIEL, *arguments]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "not_found"
    assert command.main(["--as", "nobody@example.com", *arguments]) == 1
    assert capsys.readouterr().out == ""
