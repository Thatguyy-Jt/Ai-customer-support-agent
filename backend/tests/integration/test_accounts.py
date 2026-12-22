"""Linked accounts, the conversation list, and the free test mode."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.providers.claude import ModelClient
from scripts.link_user import main as link
from scripts.seed import main as seed
from scripts.seed_data.records import AMARA, DANIEL
from scripts.serve_scripted import LABEL, KeywordModel
from tests.clerk import clerk_id, make_verifier, signed_in, with_clerk
from tests.fakes import ScriptedModel, answer

pytestmark = pytest.mark.integration
RunSql = Callable[..., list[Any]]


def load_demo_data() -> None:
    assert seed(["--as-of", datetime.now(UTC).date().isoformat()]) == 0


@pytest.fixture(autouse=True)
def seeded(empty_tables: None) -> None:
    load_demo_data()
    for email in (AMARA, DANIEL):
        assert link(["--email", email, "--clerk-id", clerk_id(email)]) == 0


@contextmanager
def api(model: ModelClient) -> Iterator[TestClient]:
    settings = with_clerk(load_settings(), anthropic_api_key=None)
    with TestClient(create_app(settings, model, make_verifier(settings))) as client:
        yield client


def send(client: TestClient, email: str, message: str, conversation: str | None = None) -> Any:
    body = {"message": message, "conversation_id": conversation}
    response = client.post("/chat", json=body, headers=signed_in(email))
    assert response.status_code == 200
    return response.json()


def listed(client: TestClient, email: str) -> Any:
    return client.get("/conversations", headers=signed_in(email)).json()["conversations"]


def test_linking(run_sql: RunSql, capsys: pytest.CaptureFixture[str]) -> None:
    query = "SELECT email FROM users WHERE clerk_user_id = $1"
    amara = clerk_id(AMARA)
    capsys.readouterr()

    assert link(["--email", AMARA, "--clerk-id", amara]) == 0
    assert "Nothing changed" in capsys.readouterr().out
    for arguments, message in (
        (["--email", DANIEL, "--clerk-id", amara], "already linked to another"),
        (["--email", "nobody@example.com", "--clerk-id", "user_x"], "No user"),
        (["--email", AMARA, "--clerk-id", "sess_x"], "not a Clerk user ID"),
    ):
        assert link(arguments) == 1
        assert message in capsys.readouterr().err
    assert run_sql(query, amara) == [(AMARA,)]

    # Loading the demo data again keeps the links.
    load_demo_data()
    assert run_sql(query, amara) == [(AMARA,)]

    assert link(["--email", AMARA, "--clerk-id", "user_replacement"]) == 0
    assert run_sql(query, amara) == []
    with api(ScriptedModel()) as client:
        assert client.get("/me", headers=signed_in(AMARA)).status_code == 403


def test_me_and_the_conversation_list_show_only_the_callers_data() -> None:
    with api(ScriptedModel(*(answer() for _ in range(4)))) as client:
        me = client.get("/me", headers=signed_in(AMARA)).json()
        assert (me["name"], me["role"]) == ("Amara Cole", "customer")
        assert listed(client, AMARA) == []

        older = send(client, AMARA, "First\nquestion")["conversation_id"]
        newer = send(client, AMARA, "Second question")["conversation_id"]
        theirs = send(client, DANIEL, "Something else")["conversation_id"]
        assert [(c["id"], c["title"]) for c in listed(client, AMARA)] == [
            (newer, "Second question"),
            (older, "First question"),
        ]
        assert [c["id"] for c in listed(client, DANIEL)] == [theirs]

        # The title stays the first message; new activity moves it to the top.
        send(client, AMARA, "More", older)
        assert next((c["id"], c["title"]) for c in listed(client, AMARA)) == (
            older,
            "First question",
        )


def test_the_list_is_limited(run_sql: RunSql) -> None:
    run_sql(
        "WITH c AS (INSERT INTO conversations (id, user_id, status) "
        "SELECT gen_random_uuid(), u.id, 'open' FROM users u, generate_series(1, 55) "
        "WHERE u.email = $1 RETURNING id) "
        "INSERT INTO messages (id, conversation_id, role, content) "
        "SELECT gen_random_uuid(), c.id, 'user', 'hi' FROM c",
        AMARA,
    )
    with api(ScriptedModel()) as client:
        assert len(listed(client, AMARA)) == 50


def test_the_free_test_mode_uses_the_real_rules(run_sql: RunSql) -> None:
    with api(KeywordModel()) as client:
        assert "in transit" in send(client, AMARA, "Where is ORD-2048?")["reply"]
        hidden = send(client, DANIEL, "Where is ord-2048?")["reply"]
        assert hidden == f"{LABEL} No matching order was found for this customer."

        refused = send(client, AMARA, "return something from ORD-1987")
        assert refused["pending_action"] is None
        assert "window for this item has ended" in refused["reply"]

        body = send(client, AMARA, "I want to return something from ORD-2031")
        assert body["reply"].startswith(LABEL)
        action = body["pending_action"]
        assert "order ORD-2031" in action["summary"]

        after = send(client, AMARA, "yes", body["conversation_id"])
        assert after["pending_action"] == action
        assert run_sql("SELECT count(*) FROM return_requests") == [(0,)]

        done = client.post(f"/actions/{action['id']}/confirm", headers=signed_in(AMARA)).json()
        assert done["reference"] == "RET-1001"

        ticket = send(client, DANIEL, "Please open a ticket")
        assert ticket["pending_action"]["kind"] == "support_ticket"
