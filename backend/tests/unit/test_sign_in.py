"""Sign-in and browser access over HTTP, without a database."""

import logging

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.config import ConfigurationError, Settings, load_settings
from app.main import create_app
from tests.clerk import SITE, make_token, make_verifier, with_clerk

MISSING_ID = "00000000-0000-0000-0000-000000000000"
ROUTES = [
    ("GET", "/me"),
    ("POST", "/chat"),
    ("GET", "/conversations"),
    ("GET", f"/conversations/{MISSING_ID}"),
    ("POST", f"/actions/{MISSING_ID}/confirm"),
    ("POST", f"/actions/{MISSING_ID}/cancel"),
]


def make_client(settings: Settings, **options: object) -> TestClient:
    settings = with_clerk(settings)
    return TestClient(create_app(settings, verifier=make_verifier(settings, **options)))


def test_every_customer_route_needs_a_valid_token(offline_settings: Settings) -> None:
    refused = [
        {},
        {"X-Demo-User": "amara.cole@example.com"},
        {"Authorization": "Bearer nonsense"},
        {"Authorization": f"Basic {make_token()}"},
        {"Authorization": f"Bearer {make_token(azp='https://evil.example')}"},
    ]
    with make_client(offline_settings) as client:
        for method, path in ROUTES:
            for headers in refused:
                body = {"message": "hi"} if path == "/chat" else None
                response = client.request(method, path, headers=headers, json=body)
                assert response.status_code == 401, (path, headers)
                assert response.json()["error"] == {
                    "code": "unauthorized",
                    "message": "Please sign in.",
                }
        assert client.get("/health/live").status_code == 200
        # A route added later must be added to the list above.
        paths = client.get("/openapi.json").json()["paths"]
        assert len([p for p in paths if not p.startswith("/health")]) == len(ROUTES)


def test_tokens_and_user_ids_are_not_logged(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    token = make_token("user_private", exp=1)
    with make_client(offline_settings) as client:
        client.get("/me", headers={"Authorization": f"Bearer {token}"})
    output = capsys.readouterr().out
    assert "ExpiredSignatureError" in output
    assert "user_private" not in output
    assert token not in output


def test_sign_in_problems_that_are_not_the_customers_fault(offline_settings: Settings) -> None:
    def down(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    headers = {"Authorization": f"Bearer {make_token()}"}
    with make_client(offline_settings, respond=down) as client:
        response = client.get("/me", headers=headers)
        assert (response.status_code, response.json()["error"]["code"]) == (503, "unavailable")
        assert "Sign-in" in response.json()["error"]["message"]
    with TestClient(create_app(offline_settings)) as client:
        assert client.get("/me", headers=headers).status_code == 503


def test_only_the_configured_site_may_read_responses(offline_settings: Settings) -> None:
    preflight = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    with make_client(offline_settings) as client:
        allowed = client.options("/chat", headers={"Origin": SITE, **preflight})
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == SITE
        assert "access-control-allow-credentials" not in allowed.headers

        refused = client.options("/chat", headers={"Origin": "https://evil.example", **preflight})
        assert refused.status_code == 400
        assert "access-control-allow-origin" not in refused.headers

        # The page must be able to read errors and their trace ID.
        error = client.get("/me", headers={"Origin": SITE})
        assert error.status_code == 401
        assert error.headers["access-control-allow-origin"] == SITE
        assert "x-trace-id" in error.headers["access-control-expose-headers"].lower()
        other = client.get("/me", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in other.headers


def test_even_a_crash_can_be_read_by_the_page(offline_settings: Settings) -> None:
    app = create_app(offline_settings)

    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("boom")

    with TestClient(app) as client:
        logging.disable(logging.CRITICAL)
        try:
            response = client.get("/crash", headers={"Origin": SITE})
        finally:
            logging.disable(logging.NOTSET)
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == SITE


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("CLERK_ISSUER", "", None),
        ("CLERK_ISSUER", "https://a.clerk.accounts.dev/", "https://a.clerk.accounts.dev"),
        (
            "ALLOWED_ORIGINS",
            "http://localhost:3000, https://shop.example/",
            ("http://localhost:3000", "https://shop.example"),
        ),
    ],
)
def test_sign_in_settings(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, expected: object
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/db")
    monkeypatch.setenv(name, value)
    assert getattr(load_settings(), name.lower()) == expected


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CLERK_ISSUER", "http://a.clerk.accounts.dev"),
        ("CLERK_ISSUER", "https://a.clerk.accounts.dev/path"),
        ("CLERK_ISSUER", "a.clerk.accounts.dev"),
        ("ALLOWED_ORIGINS", "*"),
        ("ALLOWED_ORIGINS", ""),
        ("ALLOWED_ORIGINS", "http://localhost:3000/path"),
    ],
)
def test_invalid_sign_in_settings_are_refused(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/db")
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name):
        load_settings()
