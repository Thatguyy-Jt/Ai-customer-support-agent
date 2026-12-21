import json
import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_header_body_and_log_share_one_trace_id(
    offline_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(create_app(offline_settings)) as client:
        response = client.get("/health/live?token=s3cret", headers={"X-Trace-Id": "chosen"})
    trace_id = response.headers["X-Trace-Id"]
    assert re.fullmatch(r"[0-9a-f]{32}", trace_id)
    assert response.json()["trace_id"] == trace_id

    entries = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    # The test client logs its own requests, including the query string.
    entries = [entry for entry in entries if not entry["logger"].startswith("httpx")]
    assert "s3cret" not in json.dumps(entries)
    requests = [entry for entry in entries if entry["message"] == "Request handled"]
    assert len(requests) == 1
    entry = requests[0]
    assert entry["trace_id"] == trace_id
    assert (entry["method"], entry["path"], entry["status"]) == ("GET", "/health/live", 200)
    assert entry["duration_ms"] >= 0


def test_each_request_gets_its_own_id(offline_settings: Settings) -> None:
    with TestClient(create_app(offline_settings)) as client:
        ids = {client.get("/health/live").headers["X-Trace-Id"] for _ in range(3)}
    assert len(ids) == 3
