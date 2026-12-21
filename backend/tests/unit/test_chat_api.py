"""Chat checks that need no database."""

import pytest
from fastapi.testclient import TestClient

from app.config import ConfigurationError, Settings, load_settings
from app.main import create_app
from app.security.redaction import redact

AMARA = {"X-Demo-User": "amara.cole@example.com"}


def test_chat_needs_sign_in_and_demo_sign_in_is_off_by_default(
    offline_settings: Settings,
) -> None:
    with TestClient(create_app(offline_settings)) as client:
        for headers in ({}, AMARA):
            response = client.post("/chat", json={"message": "hi"}, headers=headers)
            assert response.status_code == 401
            body = response.json()
            assert body["error"]["code"] == "unauthorized"
            assert body["trace_id"] == response.headers["X-Trace-Id"]
        path = "/conversations/00000000-0000-0000-0000-000000000000"
        assert client.get(path, headers=AMARA).status_code == 401


def test_a_database_outage_is_reported_safely(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = offline_settings.model_copy(update={"demo_auth_enabled": True})
    with TestClient(create_app(settings)) as client:
        response = client.post("/chat", json={"message": "hi"}, headers=AMARA)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "unavailable"
    output = capsys.readouterr().out
    assert "Demo sign-in is on" in output
    for private in ("s3cretpw", "amara.cole"):
        assert private not in output + response.text


def test_demo_sign_in_is_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_AUTH_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/db")
    with pytest.raises(ConfigurationError, match="DEMO_AUTH_ENABLED"):
        load_settings()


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
