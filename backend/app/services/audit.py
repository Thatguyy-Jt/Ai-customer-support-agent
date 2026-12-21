"""Records consequential actions."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent
from app.observability.trace import current_trace_id
from app.security.identity import Caller


def record_audit(
    session: AsyncSession,
    caller: Caller,
    action: str,
    resource_type: str,
    resource_id: UUID,
    outcome: str,
    **details: Any,
) -> None:
    """Add an event to the current transaction. Details must hold only codes and versions."""
    session.add(
        AuditEvent(
            actor_id=caller.user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            details=details,
            trace_id=current_trace_id(),
        )
    )
