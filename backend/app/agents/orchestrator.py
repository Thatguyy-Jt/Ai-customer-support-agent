"""Runs the conversation with the model, its tool calls, and the limits on both."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from app.config import Settings
from app.providers.claude import ModelClient, ModelUnavailableError, ToolRequest, Usage
from app.schemas.tools import Decision, Proposal, ToolSuccess
from app.security.identity import Caller
from app.security.redaction import redact
from app.tools.definitions import TOOL_SCHEMA_VERSION
from app.tools.registry import ToolRegistry, ToolResult

logger = logging.getLogger(__name__)

PROMPT_VERSION = "support_system_v2"
PROMPT_FILE = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"

Outcome = Literal["answered", "limit_reached", "refused", "unavailable", "failed"]

SAFE_REPLIES: dict[Outcome, str] = {
    "limit_reached": (
        "I couldn't finish working on that. Please try a simpler question, or contact the "
        "support team for help."
    ),
    "refused": "I'm not able to help with that request. The support team may be able to help.",
    "unavailable": "I'm temporarily unavailable. Please try again shortly.",
    "failed": (
        "Something went wrong and I couldn't answer that. Please try again, or contact the "
        "support team for help."
    ),
}


@dataclass(frozen=True)
class ChatTurn:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class ToolCallRecord:
    name: str
    # Redacted. None when the arguments were not valid.
    arguments: Any
    outcome: str
    duration_ms: int


@dataclass(frozen=True)
class AgentResult:
    reply: str
    outcome: Outcome
    tool_calls: list[ToolCallRecord]
    steps: int
    usage: Usage
    estimated_cost_usd: Decimal
    duration_ms: int
    model: str
    # Eligibility checks made during the run, for the audit trail.
    decisions: list[Decision] = field(default_factory=list)
    # The last action the agent prepared. It still needs the customer's confirmation.
    proposal: Proposal | None = None
    prompt_version: str = PROMPT_VERSION
    tool_schema_version: str = TOOL_SCHEMA_VERSION


@dataclass
class _Progress:
    """What a run has done so far. It is kept when the run is stopped early."""

    messages: list[dict[str, Any]]
    steps: int = 0
    usage: Usage = field(default_factory=Usage)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    decisions: list[Decision] = field(default_factory=list)
    proposal: Proposal | None = None


class Agent:
    def __init__(self, model: ModelClient, registry: ToolRegistry, settings: Settings) -> None:
        self._model = model
        self._registry = registry
        self._settings = settings
        self._system = PROMPT_FILE.read_text(encoding="utf-8")
        self._tools = registry.definitions()

    async def run(self, caller: Caller, conversation: Sequence[ChatTurn]) -> AgentResult:
        """Answer the last message. Problems become a safe reply, not an exception."""
        started = perf_counter()
        progress = _Progress([{"role": turn.role, "content": turn.text} for turn in conversation])
        outcome: Outcome
        text = ""
        try:
            async with asyncio.timeout(self._settings.agent_timeout_seconds):
                outcome, text = await self._loop(progress, caller)
        except TimeoutError:
            outcome = "limit_reached"
        except ModelUnavailableError:
            outcome = "unavailable"
        except Exception:
            logger.exception("Agent run failed")
            outcome = "failed"

        result = AgentResult(
            # Unfinished text is never shown.
            reply=text if outcome == "answered" else SAFE_REPLIES[outcome],
            outcome=outcome,
            tool_calls=progress.tool_calls,
            steps=progress.steps,
            usage=progress.usage,
            estimated_cost_usd=self._cost(progress.usage),
            duration_ms=round((perf_counter() - started) * 1000),
            model=self._model.model,
            decisions=progress.decisions,
            # An unfinished run never asks the customer to confirm anything.
            proposal=progress.proposal if outcome == "answered" else None,
        )
        logger.info(
            "Agent run",
            extra={
                "fields": {
                    "outcome": outcome,
                    "model": result.model,
                    "prompt_version": result.prompt_version,
                    "tool_schema_version": result.tool_schema_version,
                    "steps": result.steps,
                    "tool_calls": len(result.tool_calls),
                    "total_tokens": result.usage.total,
                    "estimated_cost_usd": str(result.estimated_cost_usd),
                    "duration_ms": result.duration_ms,
                }
            },
        )
        return result

    async def _loop(self, progress: _Progress, caller: Caller) -> tuple[Outcome, str]:
        limits = self._settings
        while True:
            reply = await self._model.create(self._system, self._tools, progress.messages)
            progress.steps += 1
            progress.usage += reply.usage

            if reply.stop_reason in ("end_turn", "stop_sequence"):
                text = reply.text.replace("\x00", " ").strip()
                return ("answered", text) if text else ("failed", "")
            if reply.stop_reason == "refusal":
                return "refused", ""
            if reply.stop_reason in ("max_tokens", "model_context_window_exceeded"):
                return "limit_reached", ""
            if reply.stop_reason != "tool_use" or not reply.tool_requests:
                logger.warning(
                    "Unexpected model reply", extra={"fields": {"stop_reason": reply.stop_reason}}
                )
                return "failed", ""

            # Checked before running tools, whose results would otherwise go unused.
            if (
                progress.steps >= limits.agent_max_steps
                or progress.usage.total >= limits.agent_max_total_tokens
                or len(progress.tool_calls) + len(reply.tool_requests) > limits.agent_max_tool_calls
            ):
                return "limit_reached", ""

            results = await asyncio.gather(
                *(self._run_tool(request, caller, progress) for request in reply.tool_requests)
            )
            progress.messages.append({"role": "assistant", "content": reply.raw_content})
            progress.messages.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": request.id,
                            "content": result.model_dump_json(),
                            "is_error": not result.ok,
                        }
                        for request, result in zip(reply.tool_requests, results, strict=True)
                    ],
                }
            )
            for result in results:
                if isinstance(result, ToolSuccess):
                    if result.decision:
                        progress.decisions.append(result.decision)
                    progress.proposal = result.proposal or progress.proposal

    async def _run_tool(
        self, request: ToolRequest, caller: Caller, progress: _Progress
    ) -> ToolResult:
        started = perf_counter()
        result = await self._registry.run(request.name, request.arguments, caller)
        outcome = "ok" if isinstance(result, ToolSuccess) else result.error.code
        progress.tool_calls.append(
            ToolCallRecord(
                name="unknown" if outcome == "unknown_tool" else request.name,
                arguments=(
                    None
                    if outcome in ("unknown_tool", "invalid_arguments")
                    else redact(request.arguments)
                ),
                outcome=outcome,
                duration_ms=round((perf_counter() - started) * 1000),
            )
        )
        return result

    def _cost(self, usage: Usage) -> Decimal:
        prices = self._settings
        dollars = (
            usage.input_tokens * prices.price_input_per_mtok
            + usage.output_tokens * prices.price_output_per_mtok
            + usage.cache_read_tokens * prices.price_cache_read_per_mtok
            + usage.cache_write_tokens * prices.price_cache_write_per_mtok
        ) / 1_000_000
        return dollars.quantize(Decimal("0.000001"))
