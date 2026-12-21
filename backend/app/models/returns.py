"""Return requests."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, one_of


class ReturnRequest(Base):
    __tablename__ = "return_requests"
    __table_args__ = (
        one_of("status", ("pending_review", "approved", "rejected")),
        # An item can have only one request that has not been rejected.
        Index(
            "uq_return_requests_open_item",
            "order_item_id",
            unique=True,
            postgresql_where=text("status IN ('pending_review', 'approved')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    reference: Mapped[str] = mapped_column(unique=True)
    order_item_id: Mapped[UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"))
    reason: Mapped[str]
    status: Mapped[str]
    # The policy that the eligibility decision was based on.
    policy_document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT")
    )
    policy_version: Mapped[int]
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    confirmed_at: Mapped[datetime]
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
