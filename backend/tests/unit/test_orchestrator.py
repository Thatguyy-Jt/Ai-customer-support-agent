"""The agent loop with a scripted model and fake tools."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.orchestrator import SAFE_REPLIES, Agent, AgentResult, ChatTurn
from app.config import Settings
from app.db import Database
from app.observability.logging import configure_logging
from app.providers.claude import ModelUnavailableError, Usage
from app.schemas.tools import OrderStatusInput, PolicySearchInput, ToolSuccess
from app.security.identity import Caller
from app.tools.definitions import Tool
from app.tools.registry import ToolRegistry
from tests.fakes import USAGE, ScriptedModel, answer, use_tools

CALLER = Caller(user_id=uuid4(), role="customer")
VALID = {"order_reference": "ORD-2048"}
seen_callers: list[Caller] = []


async def order(session: AsyncSession, caller: Caller, arguments: Any) -> ToolSuccess | None:
    seen_callers.append(caller)
    if arguments.order_reference == "ORD-9999":
        return None
    return ToolSuccess(source=arguments.order_reference, as_of=datetime.now(UTC))


async def search(session: AsyncSession, caller: Caller, arguments: Any) -> ToolSuccess:
    return ToolSuccess(source="policies", as_of=datetime.now(UTC))


TOOLS = [
    Tool("order", "Order.", OrderStatusInput, order),
    Tool("search", "Search.", PolicySearchInput, search),
]


def run(settings: Settings, model: ScriptedModel, **limits: Any) -> AgentResult:
    settings = settings.model_copy(update=limits)

    async def go() -> AgentResult:
        database = Database(settings)
        try:
            registry = ToolRegistry(database.sessions, 5, TOOLS)
            turns = [ChatTurn("user", "secret question")]
            return await Agent(model, registry, settings).run(CALLER, turns)
        finally:
            await database.dispose()

    return asyncio.run(go())


def test_an_answer_without_tools(offline_settings: Settings) -> None:
    model = ScriptedModel(answer(" Hello. "))
    result = run(offline_settings, model)
    assert (result.outcome, result.reply, result.steps) == ("answered", "Hello.", 1)
    assert result.model == "scripted-model"
    assert result.prompt_version == "support_system_v1"
    assert result.tool_schema_version == "1"
    assert model.requests[0]["messages"] == [{"role": "user", "content": "secret question"}]


def test_tool_results_go_back_together_and_history_is_unchanged(
    offline_settings: Settings,
) -> None:
    seen_callers.clear()
    first = use_tools(("order", VALID), ("order", {"order_reference": "ORD-9999"}))
    model = ScriptedModel(first, answer("It is on its way."))
    result = run(offline_settings, model)
    assert result.outcome == "answered"
    assert seen_callers == [CALLER, CALLER]

    before, after = model.requests
    assert after["system"] == before["system"]
    assert after["tools"] == before["tools"]
    assert after["messages"][:1] == before["messages"]
    assert after["messages"][1] == {"role": "assistant", "content": first.raw_content}
    results = after["messages"][2]["content"]
    assert len(after["messages"]) == 3
    assert [(r["tool_use_id"], r["is_error"]) for r in results] == [
        ("call_0", False),
        ("call_1", True),
    ]
    assert json.loads(results[1]["content"])["error"]["code"] == "not_found"


def test_malformed_and_unknown_calls_are_returned_as_errors(offline_settings: Settings) -> None:
    model = ScriptedModel(
        use_tools(("order", {**VALID, "user_id": "x"}), ("drop_tables", {"a": "b"})), answer()
    )
    result = run(offline_settings, model)
    assert result.outcome == "answered"
    calls = sorted((c.name, c.arguments, c.outcome) for c in result.tool_calls)
    assert calls == [("order", None, "invalid_arguments"), ("unknown", None, "unknown_tool")]


def test_saved_arguments_are_redacted(offline_settings: Settings) -> None:
    query = {"query": "refund for a@b.com, call +44 20 7946 0958 about ORD-2048"}
    result = run(offline_settings, ScriptedModel(use_tools(("search", query)), answer()))
    saved = json.dumps(result.tool_calls[0].arguments)
    assert "[email]" in saved
    assert "[phone]" in saved
    assert "ORD-2048" in saved
    assert "a@b.com" not in saved
    assert "7946" not in saved


def test_usage_and_cost_add_up(offline_settings: Settings) -> None:
    usage = Usage(1000, 200, 5000, 400)
    model = ScriptedModel(use_tools(("order", VALID), usage=usage), answer(usage=usage))
    result = run(offline_settings, model)
    assert result.usage == Usage(2000, 400, 10000, 800)
    # 2000 x $4 + 400 x $20 + 10000 x $0.20 + 800 x $5, per million
    assert result.estimated_cost_usd == Decimal("0.022000")


@pytest.mark.parametrize(
    "limits",
    [
        {"agent_max_steps": 2},
        {"agent_max_tool_calls": 3},
        {"agent_max_total_tokens": 2 * USAGE.total},
    ],
)
def test_limits_stop_the_run(offline_settings: Settings, limits: dict[str, Any]) -> None:
    pair = use_tools(("order", VALID), ("order", VALID))
    model = ScriptedModel(pair, pair, pair, pair, answer("too late"))
    result = run(offline_settings, model, **limits)
    assert result.outcome == "limit_reached"
    assert result.reply == SAFE_REPLIES["limit_reached"]
    assert (result.steps, len(result.tool_calls)) == (2, 2)


def test_the_time_limit_keeps_earlier_usage(offline_settings: Settings) -> None:
    model = ScriptedModel(use_tools(("order", VALID)), 30.0)
    result = run(offline_settings, model, agent_timeout_seconds=0.3)
    assert result.outcome == "limit_reached"
    assert result.usage == USAGE
    assert len(result.tool_calls) == 1


@pytest.mark.parametrize(
    ("step", "outcome"),
    [
        (answer("partial", stop_reason="max_tokens"), "limit_reached"),
        (answer("partial", stop_reason="refusal"), "refused"),
        (answer("partial", stop_reason="pause_turn"), "failed"),
        (answer("partial", stop_reason="tool_use"), "failed"),
        (answer("  "), "failed"),
        (ModelUnavailableError("secret"), "unavailable"),
        (RuntimeError("secret"), "failed"),
    ],
)
def test_other_endings_use_a_safe_reply(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str], step: Any, outcome: Any
) -> None:
    configure_logging("INFO")
    result = run(offline_settings, ScriptedModel(step))
    assert result.outcome == outcome
    assert result.reply == SAFE_REPLIES[outcome]
    output = capsys.readouterr().out
    assert "Agent run" in output
    assert "secret" not in output
    assert "partial" not in output
