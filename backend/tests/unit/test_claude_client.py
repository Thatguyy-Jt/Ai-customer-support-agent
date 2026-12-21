"""The Claude adapter against a fake HTTP server."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.config import Settings
from app.observability.logging import configure_logging
from app.providers.claude import ClaudeClient, ModelReply, ModelUnavailableError, Usage

KEY = "test-key-value"
TOOL = {"name": "t", "description": "d", "input_schema": {"type": "object"}}
Handler = Callable[[httpx2.Request], httpx2.Response]


def reply_body(content: list[dict[str, Any]], stop_reason: str) -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_read_input_tokens": 700,
            "cache_creation_input_tokens": None,
        },
    }


def call(settings: Settings, handler: Handler) -> ModelReply:
    async def go() -> ModelReply:
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        client = ClaudeClient(settings, KEY, http)
        try:
            return await client.create("rules", [TOOL], [{"role": "user", "content": "private"}])
        finally:
            await client.close()

    return asyncio.run(go())


def test_request_and_reply(offline_settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[httpx2.Request] = []
    content = [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "text", "text": "Checking."},
        {"type": "tool_use", "id": "a", "name": "t", "input": {"x": 1}},
    ]

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=reply_body(content, "tool_use"))

    configure_logging("DEBUG")
    reply = call(offline_settings, handler)

    body = json.loads(seen[0].content)
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert body["model"] == "claude-opus-5-5"
    assert body["max_tokens"] == 4096
    assert body["output_config"] == {"effort": "low"}
    assert body["tools"] == [{**TOOL, "strict": True}]
    assert body["system"][0]["text"] == "rules"
    assert "tool_choice" not in body

    assert reply.stop_reason == "tool_use"
    assert reply.text == "Checking."
    assert [(r.id, r.name, r.arguments) for r in reply.tool_requests] == [("a", "t", {"x": 1})]
    assert reply.usage == Usage(10, 5, 700, 0)
    # The thinking block must be kept for the next call.
    assert [block.type for block in reply.raw_content] == ["thinking", "text", "tool_use"]

    output = capsys.readouterr().out
    assert "Claude call" in output
    for private in (KEY, "private", "rules", "Checking."):
        assert private not in output


@pytest.mark.parametrize("status", [400, 401, 429, 500, 529])
def test_api_errors_are_hidden(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        error = {"type": "error", "error": {"type": "some_error", "message": "secret detail"}}
        return httpx2.Response(status, json=error, headers={"retry-after-ms": "1"})

    configure_logging("DEBUG")
    with pytest.raises(ModelUnavailableError) as caught:
        call(offline_settings, handler)
    assert "secret" not in str(caught.value)
    output = capsys.readouterr().out
    assert "exception_type" in output
    assert "secret" not in output


def test_timeouts_are_retried_once(offline_settings: Settings) -> None:
    attempts = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(ModelUnavailableError):
        call(offline_settings, handler)
    assert attempts == 2
