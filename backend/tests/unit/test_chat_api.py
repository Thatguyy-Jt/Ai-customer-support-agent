"""Chat checks that need no database."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, load_settings
from app.main import create_app
from app.security.redaction import redact
from app.services.conversations import make_title
from tests.clerk import make_verifier, signed_in, with_clerk


def test_a_database_outage_is_reported_safely(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = with_clerk(offline_settings)
    with TestClient(create_app(settings, verifier=make_verifier(settings))) as client:
        headers = signed_in("amara.cole@example.com")
        response = client.post("/chat", json={"message": "hi"}, headers=headers)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "unavailable"
    output = capsys.readouterr().out
    for private in ("s3cretpw", "amara"):
        assert private not in output + response.text


@pytest.mark.parametrize("value", ["", "  "])
def test_a_blank_key_counts_as_missing(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", value)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/db")
    assert load_settings().anthropic_api_key is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("mail me@example.com now", "mail [email] now"),
        ("call +44 20 7946 0958 today", "call [phone] today"),
        ("ORD-1234567890 on 21 June", "ORD-1234567890 on 21 June"),
        ({"a": ["x\x00y", 5]}, {"a": ["x y", 5]}),
    ],
)
def test_redaction(value: object, expected: object) -> None:
    assert redact(value) == expected


def test_titles_are_one_short_line() -> None:
    assert make_title("Where is\n my  order?") == "Where is my order?"
    assert make_title("x" * 60) == "x" * 60
    assert make_title("x" * 61) == "x" * 59 + "…"
