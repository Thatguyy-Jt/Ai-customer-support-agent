"""Support tickets."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, one_of


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        one_of("priority", ("low", "normal", "high", "urgent")),
        one_of("status", ("open", "in_progress", "resolved")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    reference: Mapped[str] = mapped_column(unique=True)
    topic: Mapped[str]
    description: Mapped[str]
    priority: Mapped[str]
    status: Mapped[str]
    # Set on tickets opened through the agent.
    idempotency_key: Mapped[UUID | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
