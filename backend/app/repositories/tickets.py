"""Support ticket queries. Every query is limited to one user's tickets."""

from uuid import UUID

from sqlalchemy import Sequence, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SupportTicket

TICKET_REFERENCES = Sequence("ticket_reference_seq", start=2001)


async def get_ticket_for_user(
    session: AsyncSession, user_id: UUID, reference: str
) -> SupportTicket | None:
    ticket: SupportTicket | None = await session.scalar(
        select(SupportTicket).where(
            SupportTicket.user_id == user_id, SupportTicket.reference == reference
        )
    )
    return ticket


async def next_ticket_reference(session: AsyncSession) -> str:
    return f"TCK-{await session.scalar(select(TICKET_REFERENCES.next_value()))}"
