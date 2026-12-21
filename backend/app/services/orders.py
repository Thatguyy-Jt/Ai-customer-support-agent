"""Order lookups for the signed-in customer."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.orders import get_order_for_user
from app.schemas.tools import OrderItemView, OrderResult, OrderView, ShipmentView
from app.security.identity import Caller


async def get_order_status(
    session: AsyncSession, caller: Caller, reference: str
) -> OrderResult | None:
    """Return the order, or None if it does not exist or belongs to someone else."""
    details = await get_order_for_user(session, caller.user_id, reference)
    if details is None:
        return None
    order = details.order
    return OrderResult(
        as_of=datetime.now(UTC),
        order=OrderView(
            reference=order.reference,
            status=order.status,
            placed_at=order.placed_at,
            total=order.total,
            currency=order.currency,
            items=[
                OrderItemView(
                    id=item.id,
                    name=item.name,
                    category=item.category,
                    quantity=item.quantity,
                    status=item.item_status,
                )
                for item in details.items
            ],
            shipments=[
                ShipmentView(
                    carrier=shipment.carrier,
                    tracking_ref=shipment.tracking_ref,
                    status=shipment.status,
                    estimated_delivery=shipment.estimated_delivery,
                    delivered_at=shipment.delivered_at,
                )
                for shipment in details.shipments
            ],
        ),
    )
