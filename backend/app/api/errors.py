"""Turns errors into one response shape without exposing internals."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.observability.trace import current_trace_id
from app.schemas.common import ErrorDetail, ErrorResponse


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


def register_error_handlers(app: FastAPI) -> None:
    app.exception_handler(HTTPException)(_handle_http_error)
    app.exception_handler(RequestValidationError)(_handle_validation_error)
