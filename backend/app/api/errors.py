"""Turns errors into one response shape without exposing internals."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.db import DATABASE_ERRORS
from app.observability.trace import current_trace_id
from app.schemas.common import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """An error to show the user. The message must be safe to show."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def documented_errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Describe error responses in the API docs."""
    return {status: {"model": ErrorResponse} for status in statuses}


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message), trace_id=current_trace_id())
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


def internal_error_response() -> JSONResponse:
    return error_response(500, "internal_error", "Something went wrong. Please try again.")


async def _handle_http_error(_: Request, exc: HTTPException) -> JSONResponse:
    status = HTTPStatus(exc.status_code)
    headers = dict(exc.headers) if exc.headers else None
    return error_response(status, status.name.lower(), status.phrase, headers)


async def _handle_validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
    # The details are left out because they repeat the submitted values.
    return error_response(422, "validation_error", "The request is not valid.")


async def _handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message)


async def _handle_database_error(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Database error", exc_info=exc)
    return error_response(
        503, "unavailable", "The service is temporarily unavailable. Please try again shortly."
    )


def register_error_handlers(app: FastAPI) -> None:
    app.exception_handler(ApiError)(_handle_api_error)
    for error_type in DATABASE_ERRORS:
        app.exception_handler(error_type)(_handle_database_error)
    app.exception_handler(HTTPException)(_handle_http_error)
    app.exception_handler(RequestValidationError)(_handle_validation_error)
