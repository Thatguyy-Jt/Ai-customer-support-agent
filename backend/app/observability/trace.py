"""The trace ID of the current request."""

from contextvars import ContextVar
from uuid import uuid4

TRACE_HEADER = "X-Trace-Id"

_trace_id: ContextVar[str] = ContextVar("trace_id", default="")


def current_trace_id() -> str:
    """Return the current request's trace ID, or an empty string outside a request."""
    return _trace_id.get()


def start_trace() -> str:
    """Give the current request a new ID: 32 hex characters, as in OpenTelemetry."""
    trace_id = uuid4().hex
    _trace_id.set(trace_id)
    return trace_id
