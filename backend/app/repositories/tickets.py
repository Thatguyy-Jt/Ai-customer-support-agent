"""Support ticket queries. Every query is limited to one user's tickets."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SupportTicket


async def get_ticket_for_user(
    session: AsyncSession, user_id: UUID, reference: str
) -> SupportTicket | None:
    ticket: SupportTicket | None = await session.scalar(
        select(SupportTicket).where(
            SupportTicket.user_id == user_id, SupportTicket.reference == reference
        )
    )
    return ticket
