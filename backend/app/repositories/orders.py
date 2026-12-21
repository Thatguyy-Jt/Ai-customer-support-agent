"""Order queries. Every query is limited to one user's orders."""

from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, OrderItem, Shipment


class OrderDetails(NamedTuple):
    order: Order
    items: list[OrderItem]
    shipments: list[Shipment]


async def get_order_for_user(
    session: AsyncSession, user_id: UUID, reference: str
) -> OrderDetails | None:
    owned = (Order.user_id == user_id, Order.reference == reference)
    order = await session.scalar(select(Order).where(*owned))
    if order is None:
        return None
    items = await session.scalars(
        select(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .where(*owned)
        .order_by(OrderItem.sku, OrderItem.id)
    )
    shipments = await session.scalars(
        select(Shipment)
        .join(Order, Order.id == Shipment.order_id)
        .where(*owned)
        .order_by(Shipment.estimated_delivery, Shipment.id)
    )
    return OrderDetails(order, list(items), list(shipments))
