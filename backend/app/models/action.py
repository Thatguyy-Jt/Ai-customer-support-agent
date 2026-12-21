"""Actions waiting for the customer's confirmation, and the audit trail."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, one_of


class PendingAction(Base):
    """Something the agent prepared. Only the customer can confirm it."""

    __tablename__ = "pending_actions"
    __table_args__ = (
        one_of("kind", ("return_request", "support_ticket")),
        one_of("status", ("pending", "confirmed", "cancelled", "replaced")),
        Index(
            "uq_pending_actions_pending_conversation",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="RESTRICT")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    kind: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Exactly what the customer is shown.
    summary: Mapped[str]
    status: Mapped[str]
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    resolved_at: Mapped[datetime | None]
    result_reference: Mapped[str | None]


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_resource", "resource_type", "resource_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str]
    resource_type: Mapped[str]
    resource_id: Mapped[UUID]
    outcome: Mapped[str]
    # Codes and versions only, never the customer's words.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    trace_id: Mapped[str]
    occurred_at: Mapped[datetime] = mapped_column(server_default=func.now())
