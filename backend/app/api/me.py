"""Tells the page who is signed in."""

from fastapi import APIRouter

from app.api.dependencies import CurrentUser
from app.api.errors import documented_errors
from app.observability.trace import current_trace_id
from app.schemas.me import MeResponse

router = APIRouter(tags=["me"])


@router.get("/me", responses=documented_errors(401, 403, 503))
async def me(user: CurrentUser) -> MeResponse:
    return MeResponse(name=user.name, role=user.role, trace_id=current_trace_id())
