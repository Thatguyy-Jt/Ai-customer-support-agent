"""Order lookups for the signed-in customer."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.orders import get_order_for_user
from app.repositories.returns import list_requests_for_user
from app.schemas.tools import (
    OrderItemView,
    OrderResult,
    OrderView,
    ReturnRequestView,
    ShipmentView,
)
from app.security.identity import Caller


async def get_order_status(
    session: AsyncSession, caller: Caller, reference: str
) -> OrderResult | None:
    """Return the order, or None if it does not exist or belongs to someone else."""
    details = await get_order_for_user(session, caller.user_id, reference)
    if details is None:
        return None
    order = details.order
    # Later requests overwrite earlier ones, so each item shows its latest.
    returns = {
        request.order_item_id: ReturnRequestView(reference=request.reference, status=request.status)
        for request in await list_requests_for_user(
            session, caller.user_id, [item.id for item in details.items]
        )
    }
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
                    return_request=returns.get(item.id),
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
