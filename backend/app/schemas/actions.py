"""Responses about actions that need the customer's confirmation."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.tools import ActionKind


class PendingActionView(BaseModel):
    """Prepared by the agent. Nothing is submitted until the customer confirms it."""

    id: UUID
    kind: ActionKind
    summary: str
    expires_at: datetime


class ConfirmResponse(BaseModel):
    status: Literal["confirmed"] = "confirmed"
    kind: ActionKind
    reference: str
    # The new record's own status, such as "pending_review".
    record_status: str
    message: str
    trace_id: str


class CancelResponse(BaseModel):
    status: Literal["cancelled"] = "cancelled"
    kind: ActionKind
    message: str
    trace_id: str
