"""The Claude API behind a small interface. Only this file uses the SDK."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Protocol, cast

import anthropic
import httpx2

from app.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Usage:
    """Token counts. ``input_tokens`` leaves out tokens read from or written to the cache."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
        )

    @property
    def total(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_tokens
            + self.cache_write_tokens
        )


@dataclass(frozen=True)
class ToolRequest:
    id: str
    name: str
    arguments: object


@dataclass(frozen=True)
class ModelReply:
    stop_reason: str | None
    text: str
    tool_requests: list[ToolRequest]
    usage: Usage
    # Send this back unchanged as the assistant's message to continue the run.
    raw_content: Any = field(repr=False)


class ModelUnavailableError(RuntimeError):
    """The model could not be reached or returned an error."""


class ModelClient(Protocol):
    @property
    def model(self) -> str: ...

    async def create(
        self,
        system: str,
        tools: Sequence[dict[str, Any]],
        messages: Sequence[dict[str, Any]],
    ) -> ModelReply: ...

    async def close(self) -> None: ...


class ClaudeClient:
    def __init__(
        self, settings: Settings, api_key: str, http_client: httpx2.AsyncClient | None = None
    ) -> None:
        self._model = settings.anthropic_model
        self._effort = settings.anthropic_effort
        self._max_tokens = settings.agent_max_output_tokens
        # The SDK does the retrying.
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key,
            timeout=settings.anthropic_timeout_seconds,
            max_retries=1,
            http_client=http_client,
        )

    @property
    def model(self) -> str:
        return self._model

    async def create(
        self,
        system: str,
        tools: Sequence[dict[str, Any]],
        messages: Sequence[dict[str, Any]],
    ) -> ModelReply:
        started = perf_counter()
        fields: dict[str, Any] = {"model": self._model}
        try:
            response = await self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                output_config={"effort": self._effort},
                # The first marker caches the tools and prompt, the second the conversation.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                cache_control={"type": "ephemeral"},
                tools=cast(Any, [{**tool, "strict": True} for tool in tools]),
                messages=cast(Any, list(messages)),
            )
        except anthropic.AnthropicError as exc:
            # The provider's message can repeat the request, so only the type is logged.
            fields["exception_type"] = type(exc).__name__
            raise ModelUnavailableError("The Claude API call failed.") from exc
        else:
            usage = Usage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                cache_read_tokens=response.usage.cache_read_input_tokens or 0,
                cache_write_tokens=response.usage.cache_creation_input_tokens or 0,
            )
            fields.update(stop_reason=response.stop_reason, **usage.__dict__)
            return ModelReply(
                stop_reason=response.stop_reason,
                text="".join(block.text for block in response.content if block.type == "text"),
                tool_requests=[
                    ToolRequest(block.id, block.name, block.input)
                    for block in response.content
                    if block.type == "tool_use"
                ],
                usage=usage,
                raw_content=response.content,
            )
        finally:
            fields["duration_ms"] = round((perf_counter() - started) * 1000, 2)
            logger.info("Claude call", extra={"fields": fields})

    async def close(self) -> None:
        await self._client.close()
