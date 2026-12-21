import pytest
from fastapi.testclient import TestClient

from app.api.health import get_database
from app.config import Settings
from app.main import create_app


class WorkingDatabase:
    async def ping(self) -> None:
        return None


def test_live_works_and_ready_fails_without_a_database(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(create_app(offline_settings)) as client:
        assert client.get("/health/live").status_code == 200
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "trace_id": response.headers["X-Trace-Id"],
    }
    output = capsys.readouterr().out
    assert "s3cretpw" not in output
    assert "someuser" not in output


def test_ready_when_the_database_answers(offline_settings: Settings) -> None:
    app = create_app(offline_settings)
    app.dependency_overrides[get_database] = WorkingDatabase
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
