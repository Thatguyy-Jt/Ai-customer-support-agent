"""Lets the customer confirm or cancel what the agent prepared."""

from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import Actions, CurrentCaller
from app.api.errors import ApiError, documented_errors
from app.observability.trace import current_trace_id
from app.schemas.actions import CancelResponse, ConfirmResponse
from app.services.actions import ActionNotFoundError, ActionRefusedError, RefusalCode

router = APIRouter(
    prefix="/actions", tags=["actions"], responses=documented_errors(401, 403, 404, 409, 422, 503)
)

REFUSALS: dict[RefusalCode, str] = {
    "expired": "This request has expired. Please ask the assistant to prepare it again.",
    "not_pending": "This request is no longer waiting for confirmation.",
    "not_eligible": "This item can no longer be returned, so nothing was submitted.",
}


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "The request was not found.")


@router.post("/{action_id}/confirm")
async def confirm(action_id: UUID, caller: CurrentCaller, actions: Actions) -> ConfirmResponse:
    try:
        result = await actions.confirm(caller, action_id)
    except ActionNotFoundError:
        raise _not_found() from None
    except ActionRefusedError as exc:
        raise ApiError(409, exc.code, REFUSALS[exc.code]) from None
    return ConfirmResponse(
        kind=result.kind,
        reference=result.reference,
        record_status=result.record_status,
        message=result.message,
        trace_id=current_trace_id(),
    )


@router.post("/{action_id}/cancel")
async def cancel(action_id: UUID, caller: CurrentCaller, actions: Actions) -> CancelResponse:
    try:
        kind = await actions.cancel(caller, action_id)
    except ActionNotFoundError:
        raise _not_found() from None
    except ActionRefusedError as exc:
        raise ApiError(409, exc.code, REFUSALS[exc.code]) from None
    return CancelResponse(
        kind=kind, message="Cancelled. Nothing was submitted.", trace_id=current_trace_id()
    )
