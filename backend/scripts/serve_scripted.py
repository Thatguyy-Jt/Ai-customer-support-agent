"""Run the API with a keyword script in place of Claude, to try the page for free.

The database, tools, business rules, sign-in, and confirmation are the real ones.
Only the replies are scripted, so this shows nothing about how well the agent works.

Usage: python -m scripts.serve_scripted
"""

import json
import re
import sys
from collections.abc import Sequence
from itertools import count
from typing import Any

import uvicorn

from app.config import ConfigurationError, load_settings
from app.main import create_app
from app.providers.claude import ModelReply, ToolRequest, Usage

LABEL = "[Test script, not Claude]"
HELP = (
    "I only know a few test phrases. Try an order reference such as ORD-2048, "
    '"return something from ORD-2031", or "open a ticket".'
)
ORDER_REFERENCE = re.compile(r"\bORD-[0-9]{4,10}\b", re.IGNORECASE)


class KeywordModel:
    """Chooses tools by keyword. It keeps no state: each step reads the messages."""

    model = "test-script"

    def __init__(self) -> None:
        self._ids = count(1)

    async def create(
        self, system: str, tools: Sequence[dict[str, Any]], messages: Sequence[dict[str, Any]]
    ) -> ModelReply:
        question = next(m["content"] for m in reversed(messages) if isinstance(m["content"], str))
        wants_return = "return" in question.lower()
        if messages[-1]["content"] is question:
            return self._start(question, wants_return)

        results = [json.loads(block["content"]) for block in messages[-1]["content"]]
        failed = next((result for result in results if not result["ok"]), None)
        if failed:
            return self._say(failed["error"]["message"])
        if "order" in results[0]:
            order = results[0]["order"]
            if wants_return:
                return self._use(
                    *(
                        ("check_return_eligibility", _return_of(item["id"]))
                        for item in order["items"]
                    )
                )
            return self._say(_describe(order))
        if "prepared" in results[0]:
            if results[0]["prepared"]:
                return self._say("I prepared this. Nothing is submitted until you confirm it.")
            return self._say("This could not be prepared.")
        # The eligibility checks, in the order of the previous step's tool calls.
        for block, result in zip(messages[-2]["content"], results, strict=True):
            if result["eligibility"]["eligible"]:
                return self._use(("prepare_return_request", block["input"]))
        reasons = (
            f"{r['eligibility']['item']}: {r['eligibility']['explanation']}" for r in results
        )
        return self._say("Nothing in this order can be returned.\n" + "\n".join(reasons))

    def _start(self, question: str, wants_return: bool) -> ModelReply:
        reference = ORDER_REFERENCE.search(question)
        if "ticket" in question.lower():
            ticket = {"topic": "other", "summary": question[:1000]}
            return self._use(("prepare_support_ticket", ticket))
        if reference:
            return self._use(("get_order_status", {"order_reference": reference[0]}))
        if wants_return:
            return self._say("Which order is it from? Please include its reference.")
        return self._say(HELP)

    def _use(self, *calls: tuple[str, dict[str, Any]]) -> ModelReply:
        requests = [ToolRequest(f"test_{next(self._ids)}", name, args) for name, args in calls]
        raw = [
            {"type": "tool_use", "id": r.id, "name": r.name, "input": r.arguments} for r in requests
        ]
        return ModelReply("tool_use", "", requests, Usage(), raw)

    def _say(self, text: str) -> ModelReply:
        return ModelReply("end_turn", f"{LABEL} {text}", [], Usage(), [])

    async def close(self) -> None:
        return None


def _return_of(item_id: str) -> dict[str, Any]:
    return {"order_item_id": item_id, "reason": "changed_mind"}


def _describe(order: dict[str, Any]) -> str:
    lines = [f"Order {order['reference']} is {order['status'].replace('_', ' ')}."]
    lines += [f"{item['name']} x {item['quantity']}" for item in order["items"]]
    lines += [
        f"{shipment['carrier']}: estimated delivery {shipment['estimated_delivery']}"
        for shipment in order["shipments"]
        if shipment["delivered_at"] is None
    ]
    return "\n".join(lines)


def main() -> int:
    try:
        settings = load_settings()
    except ConfigurationError as exc:
        print(exc, file=sys.stderr)
        return 1
    if settings.app_env == "production":
        print("Refusing to run the test script when APP_ENV is production.", file=sys.stderr)
        return 1
    print("Replies come from a test script, not from Claude.", file=sys.stderr)
    uvicorn.run(create_app(settings, KeywordModel()), host="127.0.0.1", port=8000)
    return 0


if __name__ == "__main__":
    sys.exit(main())
