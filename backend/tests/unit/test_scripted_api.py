"""The free test mode's script. The rest of that mode is tested with the database."""

import asyncio

import pytest

from scripts import serve_scripted
from scripts.serve_scripted import HELP, LABEL, KeywordModel


def test_refuses_to_run_in_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: object, **options: object) -> None:
        pytest.fail("must not start in production")

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/db")
    monkeypatch.setattr(serve_scripted.uvicorn, "run", fail)
    assert serve_scripted.main() == 1
    assert "production" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("message", "reply"),
    [("hello", HELP), ("yes", HELP), ("I want to return it", "Which order is it from?")],
)
def test_replies_are_labelled(message: str, reply: str) -> None:
    messages = [{"role": "user", "content": message}]
    result = asyncio.run(KeywordModel().create("", [], messages))
    assert result.text.startswith(f"{LABEL} {reply}")
    assert result.tool_requests == []
