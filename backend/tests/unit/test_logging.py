import json
import logging
import sys

import pytest

from app.observability.logging import JsonFormatter, configure_logging


def test_writes_json_with_fields(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("example").info("Hello %s", "there", extra={"fields": {"count": 2}})
    entry = json.loads(capsys.readouterr().out)
    assert entry["message"] == "Hello there"
    assert entry["level"] == "INFO"
    assert entry["count"] == 2
    assert entry["trace_id"] is None


def test_exception_message_is_left_out() -> None:
    try:
        raise ValueError("private data")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "", 0, "Failed", None, sys.exc_info())
    output = JsonFormatter().format(record)
    assert "private data" not in output
    entry = json.loads(output)
    assert entry["exception_type"] == "ValueError"
    assert "test_logging.py" in entry["exception_location"][0]


def test_uvicorn_uses_the_same_handler(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("uvicorn.error").info("Started")
    logging.getLogger("uvicorn.access").info("Duplicate")
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line)["message"] for line in lines] == ["Started"]
