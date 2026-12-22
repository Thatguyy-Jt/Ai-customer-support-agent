"""Preparing and confirming returns and tickets, with a scripted model."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.config import load_settings
from app.main import create_app
from app.services import actions as actions_module
from scripts.seed import main as seed
from scripts.seed_data.records import AMARA, DANIEL, seed_id
from tests.clerk import clerk_id, make_verifier, signed_in, with_clerk
from tests.fakes import ScriptedModel, answer, use_tools

pytestmark = pytest.mark.integration
RunSql = Callable[..., list[Any]]


def item(reference: str, sku: str) -> str:
    return str(seed_id("item", f"{reference}:{sku}"))


JACKET = item("ORD-2031", "APP-215")
SWEATER = item("ORD-2040", "APP-221")


@pytest.fixture(autouse=True)
def seeded(empty_tables: None, run_sql: RunSql) -> None:
    # Confirming uses the real date, so the demo dates must be current.
    assert seed(["--as-of", datetime.now(UTC).date().isoformat()]) == 0
    for email in (AMARA, DANIEL):
        run_sql("UPDATE users SET clerk_user_id = $1 WHERE email = $2", clerk_id(email), email)


@contextmanager
def api(*script: Any) -> Iterator[TestClient]:
    settings = with_clerk(load_settings(), anthropic_api_key=None)
    model = ScriptedModel(*script)
    with TestClient(create_app(settings, model, make_verifier(settings))) as client:
        yield client


def call(name: str, item_id: str, reason: str = "wrong_size") -> Any:
    return use_tools((name, {"order_item_id": item_id, "reason": reason}))


def ticket(topic: str = "damaged_item", **extra: Any) -> Any:
    return use_tools(("prepare_support_ticket", {"topic": topic, "summary": "It broke.", **extra}))


def chat(client: TestClient, email: str = AMARA, conversation: str | None = None) -> Any:
    response = client.post(
        "/chat",
        json={"message": "Please help", "conversation_id": conversation},
        headers=signed_in(email),
    )
    assert response.status_code == 200
    return response.json()


def act(client: TestClient, action: str, step: str = "confirm", email: str = AMARA) -> Any:
    return client.post(f"/actions/{action}/{step}", headers=signed_in(email))


def count(run_sql: RunSql, table: str) -> int:
    result: int = run_sql(f"SELECT count(*) FROM {table}")[0][0]  # noqa: S608
    return result


@pytest.mark.parametrize(
    ("email", "item_id", "code"),
    [
        (AMARA, JACKET, "eligible"),
        (AMARA, item("ORD-2031", "ELE-301"), "eligible"),
        (AMARA, item("ORD-1987", "HOM-122"), "window_closed"),
        (AMARA, item("ORD-2048", "HOM-110"), "not_delivered"),
        (DANIEL, item("ORD-2040", "ELE-318"), "window_closed"),
        (DANIEL, SWEATER, "eligible"),
        (DANIEL, item("ORD-2035", "GFT-050"), "excluded_category"),
        (DANIEL, item("ORD-2035", "PER-401"), "excluded_category"),
        (DANIEL, item("ORD-2035", "HOM-105"), "already_returned"),
        (DANIEL, JACKET, "not_found"),
        (DANIEL, str(uuid4()), "not_found"),
    ],
)
def test_seeded_items(run_sql: RunSql, email: str, item_id: str, code: str) -> None:
    with api(call("prepare_return_request", item_id), answer("I have submitted it!")) as client:
        body = chat(client, email)
    # Only an eligible item is prepared, and nothing is ever created here.
    assert (body["pending_action"] is not None) == (code == "eligible")
    assert count(run_sql, "return_requests") == 0
    checks = run_sql(
        "SELECT outcome, details->>'policy_version' FROM audit_events "
        "WHERE action = 'return_eligibility_check'"
    )
    assert checks == ([] if code == "not_found" else [(code, "2")])


def test_confirming_creates_one_reviewable_request(run_sql: RunSql) -> None:
    order = use_tools(("get_order_status", {"order_reference": "ORD-2031"}))
    script = (call("prepare_return_request", JACKET), answer("Please confirm."), order, answer())
    with api(*script) as client:
        body = chat(client)
        action = body["pending_action"]
        assert action["kind"] == "return_request"
        assert "Rain Jacket x 1 (order ORD-2031)" in action["summary"]
        headers = signed_in(AMARA)
        path = f"/conversations/{body['conversation_id']}"
        assert client.get(path, headers=headers).json()["pending_action"] == action

        first = act(client, action["id"])
        assert first.status_code == 200
        result = first.json()
        assert (result["reference"], result["record_status"]) == ("RET-1001", "pending_review")
        assert "No refund has been approved" in result["message"]

        second = act(client, action["id"]).json()
        assert {**second, "trace_id": ""} == {**result, "trace_id": ""}

        saved = client.get(path, headers=headers).json()
        assert saved["pending_action"] is None
        assert [m["content"] for m in saved["messages"]][-1] == result["message"]

        # The agent can now see the request on the order.
        chat(client, conversation=body["conversation_id"])
        model = client.app.state.conversations._agent._model  # type: ignore[attr-defined]
        assert '"reference":"RET-1001"' in str(model.requests[-1]["messages"][-1])

    rows = run_sql(
        "SELECT status, policy_version, reason, idempotency_key::text, reviewed_by "
        "FROM return_requests"
    )
    assert rows == [("pending_review", 2, "wrong_size", action["id"], None)]
    assert run_sql("SELECT item_status FROM order_items WHERE id = $1", JACKET) == [("delivered",)]
    events = run_sql("SELECT action, outcome, trace_id FROM audit_events ORDER BY occurred_at")
    assert ("return_request_created", "pending_review", result["trace_id"]) in events
    assert len([e for e in events if e[0] == "return_request_created"]) == 1


def test_simultaneous_confirmations_create_one_request(run_sql: RunSql) -> None:
    with api(call("prepare_return_request", JACKET), answer()) as client:
        action = chat(client)["pending_action"]["id"]
        with ThreadPoolExecutor(10) as pool:
            responses = list(pool.map(lambda _: act(client, action), range(10)))
    assert {r.status_code for r in responses} == {200}
    assert {r.json()["reference"] for r in responses} == {"RET-1001"}
    assert count(run_sql, "return_requests") == 1


def test_other_customers_cannot_touch_an_action(run_sql: RunSql) -> None:
    with api(call("prepare_return_request", JACKET), answer()) as client:
        action = chat(client)["pending_action"]["id"]
        for step in ("confirm", "cancel"):
            theirs = act(client, action, step, DANIEL)
            missing = act(client, str(uuid4()), step, DANIEL)
            assert theirs.status_code == missing.status_code == 404
            assert theirs.json()["error"] == missing.json()["error"]
        assert client.post(f"/actions/{action}/confirm").status_code == 401
    assert run_sql("SELECT status FROM pending_actions") == [("pending",)]
    assert count(run_sql, "return_requests") == 0


def test_actions_that_cannot_be_confirmed(run_sql: RunSql) -> None:
    prepare = call("prepare_return_request", JACKET)
    script = [prepare, answer(), prepare, answer(), prepare, answer(), ticket(), answer()]
    with api(*script) as client:
        cancelled = chat(client)["pending_action"]["id"]
        assert act(client, cancelled, "cancel").json()["status"] == "cancelled"
        assert act(client, cancelled).json()["error"]["code"] == "not_pending"

        body = chat(client)
        expired = body["pending_action"]["id"]
        run_sql("UPDATE pending_actions SET expires_at = now() WHERE id = $1", expired)
        assert act(client, expired).json()["error"]["code"] == "expired"
        assert act(client, expired, "cancel").status_code == 409
        path = f"/conversations/{body['conversation_id']}"
        response = client.get(path, headers=signed_in(AMARA))
        assert response.json()["pending_action"] is None

        body = chat(client)
        replaced = body["pending_action"]["id"]
        newer = chat(client, conversation=body["conversation_id"])["pending_action"]
        assert newer["kind"] == "support_ticket"
        refused = act(client, replaced)
        assert (refused.status_code, refused.json()["error"]["code"]) == (409, "not_pending")
        assert act(client, newer["id"]).status_code == 200
        assert act(client, newer["id"], "cancel").json()["error"]["code"] == "not_pending"
    assert count(run_sql, "return_requests") == 0
    assert run_sql(
        "SELECT details->>'reason' FROM audit_events WHERE outcome = 'refused' ORDER BY 1"
    ) == [("expired",), ("not_pending",), ("not_pending",)]


def test_an_item_cannot_be_requested_twice(run_sql: RunSql) -> None:
    prepare = call("prepare_return_request", JACKET)
    with api(prepare, answer(), prepare, answer(), prepare, answer()) as client:
        first = chat(client)["pending_action"]["id"]
        second = chat(client)["pending_action"]["id"]
        assert act(client, first).status_code == 200
        refused = act(client, second)
        assert (refused.status_code, refused.json()["error"]["code"]) == (409, "not_eligible")
        assert chat(client)["pending_action"] is None
    assert count(run_sql, "return_requests") == 1


def test_eligibility_is_checked_again_when_confirming(run_sql: RunSql) -> None:
    with api(call("prepare_return_request", JACKET), answer()) as client:
        action = chat(client)["pending_action"]["id"]
        run_sql("UPDATE shipments SET delivered_at = delivered_at - interval '60 days'")
        assert act(client, action).json()["error"]["code"] == "not_eligible"
    assert count(run_sql, "return_requests") == 0
    assert run_sql("SELECT details->>'reason' FROM audit_events WHERE outcome = 'refused'") == [
        ("window_closed",)
    ]


def test_an_unknown_policy_version_goes_to_a_person(run_sql: RunSql) -> None:
    run_sql("UPDATE documents SET version = 3 WHERE title = 'Returns Policy' AND version = 2")
    with api(call("check_return_eligibility", JACKET), answer()) as client:
        chat(client)
    assert run_sql("SELECT outcome FROM audit_events") == [("needs_person",)]


@pytest.mark.parametrize(
    ("topic", "priority"),
    [
        ("suspected_fraud", "urgent"),
        ("damaged_item", "high"),
        ("incorrect_item", "high"),
        ("missing_parcel", "high"),
        ("return_exception", "normal"),
        ("order_change", "normal"),
        ("delivery", "normal"),
        ("other", "normal"),
    ],
)
def test_ticket_priority_is_set_by_the_server(run_sql: RunSql, topic: str, priority: str) -> None:
    # A priority from the model is refused, so the first call prepares nothing.
    with api(ticket(topic, priority="low"), ticket(topic), answer()) as client:
        action = chat(client)["pending_action"]
        assert "It broke." in action["summary"]
        assert count(run_sql, "support_tickets") == 2
        result = act(client, action["id"]).json()
    assert (result["reference"], result["record_status"]) == ("TCK-2001", "open")
    assert run_sql(
        "SELECT priority, description, idempotency_key::text FROM support_tickets "
        "WHERE reference = 'TCK-2001'"
    ) == [(priority, "It broke.", action["id"])]


def test_an_unfinished_run_prepares_nothing(run_sql: RunSql) -> None:
    script = (call("prepare_return_request", JACKET), answer("x", stop_reason="max_tokens"))
    with api(*script) as client:
        body = chat(client)
    assert (body["outcome"], body["pending_action"]) == ("limit_reached", None)
    assert count(run_sql, "pending_actions") == 0


def test_a_failed_save_leaves_nothing_behind(
    run_sql: RunSql, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("INSERT", {}, Exception("down"))

    with api(call("prepare_return_request", JACKET), answer()) as client:
        action = chat(client)["pending_action"]["id"]
        messages = count(run_sql, "messages")
        events = count(run_sql, "audit_events")
        with monkeypatch.context() as patch:
            # The audit event is the last write, so everything else is already pending.
            patch.setattr(actions_module, "record_audit", fail)
            assert act(client, action).status_code == 503
        assert count(run_sql, "return_requests") == 0
        assert run_sql("SELECT status FROM pending_actions") == [("pending",)]
        assert (count(run_sql, "messages"), count(run_sql, "audit_events")) == (messages, events)
        assert act(client, action).status_code == 200


def test_audit_and_logs_hold_no_customer_text(
    run_sql: RunSql, capsys: pytest.CaptureFixture[str]
) -> None:
    with api(ticket(), answer("Please confirm.")) as client:
        act(client, chat(client)["pending_action"]["id"])
    audit = str(run_sql("SELECT details::text FROM audit_events"))
    output = capsys.readouterr().out
    for private in ("It broke", "Please", AMARA, "Amara"):
        assert private not in audit
        assert private not in output
