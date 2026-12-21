from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client(offline_settings: Settings) -> Iterator[TestClient]:
    app = create_app(offline_settings)

    @app.get("/number/{value}")
    async def number(value: int) -> int:
        return value

    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("private data")

    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/missing", 404, "not_found"),
        ("POST", "/health/live", 405, "method_not_allowed"),
        ("GET", "/number/private", 422, "validation_error"),
        ("GET", "/crash", 500, "internal_error"),
    ],
)
def test_errors_share_one_safe_shape(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
    method: str,
    path: str,
    status: int,
    code: str,
) -> None:
    response = client.request(method, path)
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error", "trace_id"}
    assert body["error"]["code"] == code
    assert body["trace_id"] == response.headers["X-Trace-Id"]
    assert "private" not in response.text
    assert "private data" not in capsys.readouterr().out


def test_method_not_allowed_keeps_the_allow_header(client: TestClient) -> None:
    assert client.post("/health/live").headers["Allow"] == "GET"
