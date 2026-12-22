"""Chat over HTTP with a real database and a scripted model."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.providers.claude import ModelUnavailableError
from scripts.seed import main as seed
from scripts.seed_data.records import AMARA, DANIEL
from tests.clerk import clerk_id, make_verifier, signed_in, with_clerk
from tests.fakes import ScriptedModel, answer, use_tools

pytestmark = pytest.mark.integration
RunSql = Callable[..., list[Any]]
ORDER = ("get_order_status", {"order_reference": "ORD-2048"})


@pytest.fixture(autouse=True)
def seeded(empty_tables: None, run_sql: RunSql) -> None:
    assert seed(["--as-of", "2026-06-15"]) == 0
    for email in (AMARA, DANIEL):
        run_sql("UPDATE users SET clerk_user_id = $1 WHERE email = $2", clerk_id(email), email)


@contextmanager
def api(model: ScriptedModel | None, **changes: Any) -> Iterator[TestClient]:
    # The developer's own key must never be used here.
    settings = with_clerk(load_settings(), anthropic_api_key=None, **changes)
    with TestClient(create_app(settings, model, make_verifier(settings))) as client:
        yield client


def send(client: TestClient, email: str, message: str, conversation: str | None = None) -> Any:
    body = {"message": message, "conversation_id": conversation}
    return client.post("/chat", json=body, headers=signed_in(email))


def test_a_conversation_is_answered_and_saved(
    run_sql: RunSql, capsys: pytest.CaptureFixture[str]
) -> None:
    model = ScriptedModel(use_tools(ORDER), answer("On its way."), answer("A scarf."))
    with api(model) as client:
        first = send(client, AMARA, "  Where is ORD-2048?  ")
        assert first.status_code == 200
        body = first.json()
        assert (body["reply"], body["outcome"]) == ("On its way.", "answered")
        assert body["trace_id"] == first.headers["X-Trace-Id"]
        conversation = body["conversation_id"]

        # The tool really read this customer's order.
        result = model.requests[1]["messages"][2]["content"][0]
        assert result["is_error"] is False
        assert "Northwind Parcel" in result["content"]

        assert send(client, AMARA, "What is in it?", conversation).status_code == 200
        assert model.requests[2]["messages"] == [
            {"role": "user", "content": "Where is ORD-2048?"},
            {"role": "assistant", "content": "On its way."},
            {"role": "user", "content": "What is in it?"},
        ]

        saved = client.get(f"/conversations/{conversation}", headers=signed_in(AMARA))
        assert [(m["role"], m["content"]) for m in saved.json()["messages"]] == [
            ("user", "Where is ORD-2048?"),
            ("assistant", "On its way."),
            ("user", "What is in it?"),
            ("assistant", "A scarf."),
        ]

    run = run_sql(
        "SELECT outcome, model, prompt_version, tool_schema_version, steps, input_tokens, "
        "estimated_cost_usd::text, trace_id FROM agent_runs ORDER BY created_at LIMIT 1"
    )[0]
    assert run[:4] == ("answered", "scripted-model", "support_system_v2", "2")
    assert run[4:] == (2, 2000, "0.012000", body["trace_id"])
    assert run_sql("SELECT tool_name, arguments->>'order_reference', outcome FROM tool_calls") == [
        ("get_order_status", "ORD-2048", "ok")
    ]
    output = capsys.readouterr().out
    for private in ("ORD-2048", "On its way", AMARA):
        assert private not in output


def test_customers_are_kept_apart(run_sql: RunSql) -> None:
    model = ScriptedModel(use_tools(ORDER), answer("Not found."), answer("Hello."))
    with api(model) as client:
        assert send(client, DANIEL, "Where is ORD-2048?").status_code == 200
        result = model.requests[1]["messages"][2]["content"][0]
        assert result["is_error"] is True
        assert "not_found" in result["content"]
        assert "Northwind" not in result["content"]

        theirs = send(client, AMARA, "Hi").json()["conversation_id"]
        messages_before = run_sql("SELECT count(*) FROM messages")
        for conversation in (theirs, str(uuid4())):
            headers = signed_in(DANIEL)
            read = client.get(f"/conversations/{conversation}", headers=headers)
            write = send(client, DANIEL, "Hi", conversation)
            for response in (read, write):
                assert response.status_code == 404
                assert response.json()["error"] == {
                    "code": "not_found",
                    "message": "The conversation was not found.",
                }
        assert run_sql("SELECT count(*) FROM messages") == messages_before
    assert len(model.requests) == 3


def test_a_model_outage_keeps_the_message(run_sql: RunSql) -> None:
    with api(ScriptedModel(ModelUnavailableError("x"))) as client:
        response = send(client, AMARA, "Hello")
    assert response.status_code == 200
    assert response.json()["outcome"] == "unavailable"
    assert run_sql("SELECT role FROM messages ORDER BY created_at") == [("user",), ("assistant",)]
    assert run_sql("SELECT outcome, steps FROM agent_runs") == [("unavailable", 0)]


def test_the_hourly_limit_applies_to_each_user(run_sql: RunSql) -> None:
    model = ScriptedModel(answer(), answer(), answer(), answer())
    with api(model, chat_messages_per_hour=2) as client:
        assert [send(client, AMARA, "Hi").status_code for _ in range(3)] == [200, 200, 429]
        assert send(client, DANIEL, "Hi").status_code == 200
        assert len(model.requests) == 3
        run_sql("UPDATE messages SET created_at = created_at - interval '61 minutes'")
        assert send(client, AMARA, "Hi").status_code == 200


def test_long_histories_are_trimmed_to_start_with_the_customer() -> None:
    model = ScriptedModel(*(answer(f"reply {i}") for i in range(4)))
    with api(model, agent_history_messages=4) as client:
        conversation = None
        for i in range(4):
            response = send(client, AMARA, f"question {i}", conversation)
            conversation = response.json()["conversation_id"]
    assert [m["content"] for m in model.requests[3]["messages"]] == [
        "question 2",
        "reply 2",
        "question 3",
    ]


def test_invalid_requests_are_rejected() -> None:
    bodies: list[dict[str, Any]] = [
        {},
        {"message": "  "},
        {"message": "x" * 2001},
        {"message": "hi", "user_id": "1"},
        {"message": "hi", "conversation_id": "not-an-id"},
    ]
    model = ScriptedModel()
    with api(model) as client:
        for body in bodies:
            response = client.post("/chat", json=body, headers=signed_in(AMARA))
            assert response.status_code == 422, body
    assert model.requests == []


def test_chat_without_a_key_or_a_known_user(run_sql: RunSql) -> None:
    with api(None) as client:
        assert client.get("/health/ready").status_code == 200
        response = send(client, AMARA, "Hi")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "unavailable"
        unlinked = send(client, "nobody@example.com", "Hi")
        assert (unlinked.status_code, unlinked.json()["error"]["code"]) == (403, "not_linked")
    assert run_sql("SELECT count(*) FROM messages") == [(0,)]


def test_odd_text_is_stored_safely() -> None:
    model = ScriptedModel(
        use_tools(("search_support_policy", {"query": "a\x00b"})), answer("one\x00two")
    )
    with api(model) as client:
        response = send(client, AMARA, "null \x00 and '; DROP TABLE messages; --")
    assert response.json()["reply"] == "one two"
