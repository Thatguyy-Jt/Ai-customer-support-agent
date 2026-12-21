"""Request tracing, request logging, and handling of unexpected errors."""

import logging
from time import perf_counter

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import internal_error_response
from app.observability.trace import TRACE_HEADER, start_trace

logger = logging.getLogger("app.request")


class TraceMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Always generated here: an ID sent by the client is not trusted.
        trace_id = start_trace()
        started = perf_counter()
        status: int | None = None

        async def send_with_trace(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[TRACE_HEADER] = trace_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_trace)
        except Exception:
            logger.exception("Unhandled exception")
            if status is not None:
                raise  # Too late to change the response; let the server close it.
            await internal_error_response()(scope, receive, send_with_trace)
        finally:
            logger.info(
                "Request handled",
                extra={
                    "fields": {
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round((perf_counter() - started) * 1000, 2),
                    }
                },
            )
