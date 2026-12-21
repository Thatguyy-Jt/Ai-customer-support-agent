"""Queries about returning items. Every read is limited to one user's orders."""

from collections.abc import Sequence
from datetime import datetime
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import Sequence as DatabaseSequence
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, OrderItem, ReturnRequest, Shipment

RETURN_REFERENCES = DatabaseSequence("return_reference_seq", start=1001)


class OwnedItem(NamedTuple):
    item: OrderItem
    order_reference: str
    # The latest delivery on the order, because items are not linked to shipments.
    delivered_at: datetime | None


async def get_item_for_user(
    session: AsyncSession, user_id: UUID, item_id: UUID
) -> OwnedItem | None:
    delivered_at = (
        select(func.max(Shipment.delivered_at))
        .where(Shipment.order_id == Order.id)
        .scalar_subquery()
    )
    row = (
        await session.execute(
            select(OrderItem, Order.reference, delivered_at)
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.user_id == user_id, OrderItem.id == item_id)
        )
    ).one_or_none()
    return OwnedItem(*row) if row else None


async def list_requests_for_user(
    session: AsyncSession, user_id: UUID, item_ids: Sequence[UUID]
) -> list[ReturnRequest]:
    """Return the requests for these items, oldest first."""
    requests = await session.scalars(
        select(ReturnRequest)
        .join(OrderItem, OrderItem.id == ReturnRequest.order_item_id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.user_id == user_id, OrderItem.id.in_(item_ids))
        .order_by(ReturnRequest.created_at, ReturnRequest.id)
    )
    return list(requests)


async def next_return_reference(session: AsyncSession) -> str:
    return f"RET-{await session.scalar(select(RETURN_REFERENCES.next_value()))}"
