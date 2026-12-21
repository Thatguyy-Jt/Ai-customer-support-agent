"""Support ticket lookups for the signed-in customer."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.tickets import get_ticket_for_user
from app.schemas.tools import TicketResult, TicketView
from app.security.identity import Caller


async def get_ticket_status(
    session: AsyncSession, caller: Caller, reference: str
) -> TicketResult | None:
    """Return the ticket, or None if it does not exist or belongs to someone else."""
    ticket = await get_ticket_for_user(session, caller.user_id, reference)
    if ticket is None:
        return None
    return TicketResult(
        as_of=datetime.now(UTC),
        ticket=TicketView(
            reference=ticket.reference,
            topic=ticket.topic,
            status=ticket.status,
            created_at=ticket.created_at,
        ),
    )
