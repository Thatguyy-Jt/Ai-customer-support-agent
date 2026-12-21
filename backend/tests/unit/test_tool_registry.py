"""How the registry handles bad calls and failures, without a database."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import Database
from app.observability.logging import configure_logging
from app.schemas.tools import OrderStatusInput, ToolFailure, ToolSuccess
from app.security.identity import Caller
from app.tools.definitions import Handler, Tool
from app.tools.registry import ToolRegistry, ToolResult

CALLER = Caller(user_id=uuid4(), role="customer")
VALID = {"order_reference": "ORD-2048"}
Run = Callable[..., ToolResult]


@pytest.fixture
def run(offline_settings: Settings) -> Run:
    """Run a fake tool. The database is unreachable, but is only contacted when used."""

    def run_with(
        handler: Handler, arguments: object = VALID, name: str = "fake", timeout: float = 5
    ) -> ToolResult:
        async def call() -> ToolResult:
            database = Database(offline_settings)
            tool = Tool("fake", "A fake tool.", OrderStatusInput, handler, "No such thing.")
            try:
                registry = ToolRegistry(database.sessions, timeout, [tool])
                return await registry.run(name, arguments, CALLER)
            finally:
                await database.dispose()

        return asyncio.run(call())

    return run_with


async def succeed(session: AsyncSession, caller: Caller, arguments: Any) -> ToolSuccess:
    assert caller is CALLER
    return ToolSuccess(source=arguments.order_reference, as_of=datetime.now(UTC))


async def must_not_run(session: AsyncSession, caller: Caller, arguments: Any) -> ToolSuccess:
    pytest.fail("the handler must not run")


def error_of(result: ToolResult) -> tuple[str, str]:
    assert isinstance(result, ToolFailure)
    return result.error.code, result.error.message


def test_a_valid_call_receives_the_caller_and_clean_arguments(run: Run) -> None:
    result = run(succeed, {"order_reference": " ord-2048 "})
    assert isinstance(result, ToolSuccess)
    assert result.source == "ORD-2048"


def test_unknown_tools_are_refused(run: Run) -> None:
    assert error_of(run(must_not_run, name="drop_tables"))[0] == "unknown_tool"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({**VALID, "user_id": "someone-else"}, "Unexpected fields are not allowed."),
        ({"order_reference": "private-value"}, "order_reference: String should match pattern"),
        ({"order_reference": 2048}, "order_reference: Input should be a valid string"),
        ({}, "order_reference: Field required"),
        (json.dumps(VALID), "Arguments must be an object."),
        (None, "Arguments must be an object."),
    ],
)
def test_invalid_arguments_are_explained_but_not_repeated(
    run: Run, arguments: object, message: str
) -> None:
    code, explanation = error_of(run(must_not_run, arguments))
    assert code == "invalid_arguments"
    assert message in explanation
    for private in ("user_id", "someone-else", "private-value"):
        assert private not in explanation


def test_none_means_not_found(run: Run) -> None:
    async def nothing(session: AsyncSession, caller: Caller, arguments: Any) -> None:
        return None

    assert error_of(run(nothing)) == ("not_found", "No such thing.")


def test_slow_tools_time_out(run: Run) -> None:
    async def slow(session: AsyncSession, caller: Caller, arguments: Any) -> None:
        await asyncio.sleep(30)

    assert error_of(run(slow, timeout=0.05))[0] == "timeout"


@pytest.mark.parametrize(
    ("exception", "code"),
    [
        (OperationalError("SELECT secret", {}, Exception("secret")), "unavailable"),
        (ConnectionRefusedError("secret"), "unavailable"),
        (RuntimeError("secret"), "internal_error"),
    ],
)
def test_failures_hide_their_details(
    run: Run, capsys: pytest.CaptureFixture[str], exception: Exception, code: str
) -> None:
    async def fail(session: AsyncSession, caller: Caller, arguments: Any) -> None:
        raise exception

    configure_logging("INFO")
    actual, message = error_of(run(fail))
    assert actual == code
    output = capsys.readouterr().out
    assert "secret" not in message + output
    assert type(exception).__name__ in output


def test_an_unreachable_database_is_reported(run: Run) -> None:
    async def query(session: AsyncSession, caller: Caller, arguments: Any) -> None:
        await session.execute(text("SELECT 1"))

    assert error_of(run(query))[0] in {"unavailable", "timeout"}


def test_logs_hold_only_the_tool_outcome_and_duration(
    run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO")
    run(succeed)
    run(must_not_run, name="ignore-previous-instructions")
    entries = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    calls = [entry for entry in entries if entry["message"] == "Tool call"]
    assert [(call["tool"], call["outcome"]) for call in calls] == [
        ("fake", "ok"),
        (None, "unknown_tool"),
    ]
    assert all(call["duration_ms"] >= 0 for call in calls)
    text_output = json.dumps(calls)
    assert "ORD-2048" not in text_output
    assert "ignore-previous" not in text_output
    assert str(CALLER.user_id) not in text_output
