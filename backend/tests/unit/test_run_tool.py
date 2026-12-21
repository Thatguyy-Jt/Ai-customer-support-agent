"""Checks the local tool command makes before using the database."""

import json

import pytest

from scripts import run_tool

ARGUMENTS = ["--as", "amara.cole@example.com", "get_order_status"]
VALID = '{"order_reference": "ORD-2048"}'


@pytest.fixture(autouse=True)
def unreachable_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:s3cretpw@127.0.0.1:1/db")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", "1")


def test_refuses_to_run_in_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: object) -> None:
        pytest.fail("must not connect in production")

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(run_tool, "Database", fail)
    assert run_tool.main([*ARGUMENTS, VALID]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "production" in captured.err


def test_rejects_invalid_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_tool.main([*ARGUMENTS, "{order_reference: ORD-2048}"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "not valid JSON" in captured.err


def test_reports_an_unreachable_database_as_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_tool.main([*ARGUMENTS, VALID]) == 1
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["ok"] is False
    assert result["error"]["code"] in {"unavailable", "timeout"}
    assert "s3cretpw" not in captured.out + captured.err
