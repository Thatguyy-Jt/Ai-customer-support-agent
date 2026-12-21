"""Looks up, prepares, and creates support tickets."""

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PendingAction, SupportTicket
from app.repositories.tickets import get_ticket_for_user, next_ticket_reference
from app.schemas.tools import PreparedResult, Proposal, TicketResult, TicketTopic, TicketView
from app.security.identity import Caller

Priority = Literal["low", "normal", "high", "urgent"]

# The server decides the priority. The model cannot suggest one.
TOPICS: dict[TicketTopic, tuple[str, Priority]] = {
    "suspected_fraud": ("Suspected fraud", "urgent"),
    "damaged_item": ("Damaged item", "high"),
    "incorrect_item": ("Incorrect item", "high"),
    "missing_parcel": ("Missing parcel", "high"),
    "return_exception": ("Return exception", "normal"),
    "order_change": ("Order change", "normal"),
    "delivery": ("Delivery", "normal"),
    "other": ("Other", "normal"),
}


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


def prepare_support_ticket(topic: TicketTopic, description: str) -> PreparedResult:
    """Describe the ticket for the customer to confirm. Nothing is written."""
    summary = f"Support ticket\nTopic: {TOPICS[topic][0]}\nDetails: {description}"
    return PreparedResult(
        source="ticket_service",
        as_of=datetime.now(UTC),
        prepared=True,
        summary=summary,
        proposal=Proposal(
            kind="support_ticket",
            summary=summary,
            details={"topic": topic, "description": description},
        ),
    )


async def create_support_ticket(
    session: AsyncSession, caller: Caller, action: PendingAction
) -> SupportTicket:
    """Create the confirmed ticket."""
    label, priority = TOPICS[action.details["topic"]]
    ticket = SupportTicket(
        id=uuid4(),
        user_id=caller.user_id,
        reference=await next_ticket_reference(session),
        topic=label,
        description=action.details["description"],
        priority=priority,
        status="open",
        idempotency_key=action.id,
    )
    session.add(ticket)
    await session.flush()
    return ticket
