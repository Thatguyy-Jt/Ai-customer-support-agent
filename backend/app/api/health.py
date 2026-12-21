"""Liveness and readiness checks."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.db import Database
from app.observability.trace import current_trace_id
from app.schemas.common import HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


def get_database(request: Request) -> Database:
    database: Database = request.app.state.database
    return database


@router.get("/live")
async def live() -> HealthResponse:
    return HealthResponse(status="ok", trace_id=current_trace_id())


@router.get("/ready", responses={503: {"model": HealthResponse}})
async def ready(
    response: Response, database: Annotated[Database, Depends(get_database)]
) -> HealthResponse:
    try:
        await database.ping()
    except Exception as exc:  # Any failure means not ready; drivers raise many types.
        logger.warning(
            "Database not ready", extra={"fields": {"exception_type": type(exc).__name__}}
        )
        response.status_code = 503
        return HealthResponse(status="unavailable", trace_id=current_trace_id())
    return HealthResponse(status="ok", trace_id=current_trace_id())
