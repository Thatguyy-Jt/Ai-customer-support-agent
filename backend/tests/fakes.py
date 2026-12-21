"""A scripted stand-in for Claude."""

import asyncio
import copy
from collections.abc import Sequence
from typing import Any

from app.providers.claude import ModelReply, ToolRequest, Usage

USAGE = Usage(input_tokens=1000, output_tokens=100)


def answer(text: str = "Done.", stop_reason: str = "end_turn", usage: Usage = USAGE) -> ModelReply:
    return ModelReply(stop_reason, text, [], usage, [{"type": "text", "text": text}])


def use_tools(*calls: tuple[str, object], usage: Usage = USAGE) -> ModelReply:
    requests = [ToolRequest(f"call_{i}", name, args) for i, (name, args) in enumerate(calls)]
    raw = [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        *({"type": "tool_use", "id": r.id, "name": r.name, "input": r.arguments} for r in requests),
    ]
    return ModelReply("tool_use", "Let me check.", requests, usage, raw)


class ScriptedModel:
    """Returns the given replies in order. An exception is raised; a number is a delay."""

    model = "scripted-model"

    def __init__(self, *script: ModelReply | Exception | float) -> None:
        self.script = list(script)
        self.requests: list[dict[str, Any]] = []

    async def create(
        self, system: str, tools: Sequence[dict[str, Any]], messages: Sequence[dict[str, Any]]
    ) -> ModelReply:
        self.requests.append(
            copy.deepcopy({"system": system, "tools": list(tools), "messages": list(messages)})
        )
        step = self.script.pop(0)
        if isinstance(step, float):
            await asyncio.sleep(step)
            return answer()
        if isinstance(step, Exception):
            raise step
        return step

    async def close(self) -> None:
        return None
