"""Orders, their items, and their shipments."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, one_of


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        one_of("status", ("processing", "in_transit", "delivered", "cancelled")),
        CheckConstraint("total >= 0", name="total"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    reference: Mapped[str] = mapped_column(unique=True)
    status: Mapped[str]
    placed_at: Mapped[datetime]
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str]


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        one_of("category", ("electronics", "apparel", "home", "personal_care", "gift_card")),
        one_of("item_status", ("pending", "shipped", "delivered", "returned", "cancelled")),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("unit_price >= 0", name="unit_price"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    sku: Mapped[str]
    name: Mapped[str]
    category: Mapped[str]
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    item_status: Mapped[str]


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (
        one_of("status", ("in_transit", "delayed", "delivered")),
        CheckConstraint("(status = 'delivered') = (delivered_at IS NOT NULL)", name="delivered_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    carrier: Mapped[str]
    tracking_ref: Mapped[str]
    status: Mapped[str]
    estimated_delivery: Mapped[date]
    delivered_at: Mapped[datetime | None]
