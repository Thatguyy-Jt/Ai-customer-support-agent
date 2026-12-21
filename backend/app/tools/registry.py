"""Runs tools safely. This is the only way to call one."""

import asyncio
import logging
from collections.abc import Sequence
from time import perf_counter
from typing import Any

import asyncpg
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.schemas.tools import ToolError, ToolErrorCode, ToolFailure, ToolInput, ToolSuccess
from app.security.identity import Caller
from app.tools.definitions import TOOLS, Tool

logger = logging.getLogger(__name__)

ToolResult = ToolSuccess | ToolFailure

# asyncpg errors raised while connecting are not always wrapped by SQLAlchemy.
DATABASE_ERRORS = (SQLAlchemyError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError)


def failure(code: ToolErrorCode, message: str) -> ToolFailure:
    return ToolFailure(error=ToolError(code=code, message=message))


def failure_from_exception(exc: Exception) -> ToolFailure:
    """Describe a failure without revealing internal details."""
    # TimeoutError is an OSError, so it has to be checked first.
    if isinstance(exc, TimeoutError):
        return failure("timeout", "The lookup took too long and could not be completed.")
    if isinstance(exc, DATABASE_ERRORS):
        return failure("unavailable", "The lookup could not be completed right now.")
    return failure("internal_error", "Something went wrong and the lookup was not completed.")


def _explain(error: ValidationError, model: type[ToolInput]) -> str:
    """List what to fix, without repeating values or unexpected field names."""
    problems = []
    for item in error.errors(include_input=False, include_url=False, include_context=False):
        field = item["loc"][0] if item["loc"] else None
        if field is None:
            problem = "Arguments must be an object."
        elif field in model.model_fields:
            problem = f"{field}: {item['msg']}."
        else:
            problem = "Unexpected fields are not allowed."
        if problem not in problems:
            problems.append(problem)
    return " ".join(problems)


class ToolRegistry:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        timeout_seconds: float,
        tools: Sequence[Tool] = TOOLS,
    ) -> None:
        self._sessions = sessions
        self._timeout = timeout_seconds
        self._tools = {tool.name: tool for tool in tools}

    def definitions(self) -> list[dict[str, Any]]:
        return [tool.definition() for tool in self._tools.values()]

    async def run(self, name: str, arguments: object, caller: Caller) -> ToolResult:
        """Run a tool for the caller. Problems are returned as failures, not raised."""
        started = perf_counter()
        tool = self._tools.get(name)
        # The name and arguments come from the model, so neither is logged as given.
        fields: dict[str, Any] = {"tool": tool.name if tool else None}

        result: ToolResult
        if tool is None:
            result = failure("unknown_tool", "There is no tool with that name.")
        else:
            try:
                result = await self._call(tool, arguments, caller)
            except Exception as exc:  # Tools must never crash the agent.
                result = failure_from_exception(exc)
                fields["exception_type"] = type(exc).__name__

        fields["outcome"] = "ok" if isinstance(result, ToolSuccess) else result.error.code
        fields["duration_ms"] = round((perf_counter() - started) * 1000, 2)
        logger.info("Tool call", extra={"fields": fields})
        return result

    async def _call(self, tool: Tool, arguments: object, caller: Caller) -> ToolResult:
        try:
            parsed = tool.input_model.model_validate(arguments)
        except ValidationError as exc:
            return failure("invalid_arguments", _explain(exc, tool.input_model))
        async with asyncio.timeout(self._timeout), self._sessions() as session:
            result = await tool.handler(session, caller, parsed)
        return result or failure("not_found", tool.not_found_message)
