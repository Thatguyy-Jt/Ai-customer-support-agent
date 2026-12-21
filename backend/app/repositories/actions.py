"""Queries for actions that wait for confirmation, limited to one user."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PendingAction


async def get_action_for_user(
    session: AsyncSession, user_id: UUID, action_id: UUID
) -> PendingAction | None:
    action: PendingAction | None = await session.scalar(
        select(PendingAction).where(PendingAction.user_id == user_id, PendingAction.id == action_id)
    )
    return action


async def get_current_action_for_user(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, now: datetime
) -> PendingAction | None:
    """Return the conversation's action that can still be confirmed, if there is one."""
    action: PendingAction | None = await session.scalar(
        select(PendingAction).where(
            PendingAction.user_id == user_id,
            PendingAction.conversation_id == conversation_id,
            PendingAction.status == "pending",
            PendingAction.expires_at > now,
        )
    )
    return action


async def replace_pending_actions(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, now: datetime
) -> None:
    await session.execute(
        update(PendingAction)
        .where(
            PendingAction.user_id == user_id,
            PendingAction.conversation_id == conversation_id,
            PendingAction.status == "pending",
        )
        .values(status="replaced", resolved_at=now)
    )
