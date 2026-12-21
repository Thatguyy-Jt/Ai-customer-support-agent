"""Tool definitions and input checks."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.tools import OrderStatusInput, PolicySearchInput, TicketStatusInput
from app.tools.definitions import TOOLS


def test_definitions_are_strict_and_never_ask_for_identity() -> None:
    definitions = [tool.definition() for tool in TOOLS]
    assert [d["name"] for d in definitions] == [
        "get_order_status",
        "get_ticket_status",
        "search_support_policy",
        "check_return_eligibility",
        "prepare_return_request",
        "prepare_support_ticket",
    ]
    for definition in definitions:
        assert set(definition) == {"name", "description", "input_schema"}
        schema = definition["input_schema"]
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert schema["required"]
        text = json.dumps(schema)
        assert "minLength" not in text
        assert "maxLength" not in text
        for field in schema["properties"]:
            assert not any(word in field for word in ("user", "customer", "email"))


@pytest.mark.parametrize("value", ["ORD-2048", " ord-2048 ", "ORD-1234567890"])
def test_references_are_normalised(value: str) -> None:
    parsed = OrderStatusInput.model_validate({"order_reference": value})
    assert parsed.order_reference == value.strip().upper()


@pytest.mark.parametrize(
    "value", ["", "2048", "ORD-123", "ORD-12345678901", "ORD-2048\nX", "TCK-1001", "ORD-٢٠٤٨", 2048]
)
def test_malformed_references_are_rejected(value: Any) -> None:
    with pytest.raises(ValidationError):
        OrderStatusInput.model_validate({"order_reference": value})


def test_ticket_references_have_their_own_prefix() -> None:
    assert TicketStatusInput.model_validate({"ticket_reference": "tck-1001"})
    with pytest.raises(ValidationError):
        TicketStatusInput.model_validate({"ticket_reference": "ORD-2048"})


def test_policy_queries_are_cleaned_and_bounded() -> None:
    assert PolicySearchInput.model_validate({"query": " a\x00b "}).query == "a b"
    assert PolicySearchInput.model_validate({"query": "x" * 300, "category": "faq"})
    for bad in ({"query": "  "}, {"query": "x" * 301}, {"query": "x", "category": "secret"}):
        with pytest.raises(ValidationError):
            PolicySearchInput.model_validate(bad)
