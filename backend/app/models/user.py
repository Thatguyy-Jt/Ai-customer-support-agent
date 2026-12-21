"""Customers and support operators."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, one_of


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", ("customer", "operator")),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # Null until the user is linked to a Clerk account.
    clerk_user_id: Mapped[str | None] = mapped_column(unique=True)
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    role: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
