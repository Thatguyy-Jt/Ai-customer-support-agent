"""Conversation queries. Every read is limited to one user's conversations."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message


async def get_conversation_for_user(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> Conversation | None:
    conversation: Conversation | None = await session.scalar(
        select(Conversation).where(
            Conversation.user_id == user_id, Conversation.id == conversation_id
        )
    )
    return conversation


async def list_messages_for_user(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, limit: int | None = None
) -> list[Message]:
    """Return messages from oldest to newest. A limit keeps the newest ones."""
    messages = await session.scalars(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, Conversation.id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id)
        .limit(limit)
    )
    return list(messages)[::-1]


async def count_user_messages_since(session: AsyncSession, user_id: UUID, since: datetime) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, Message.role == "user", Message.created_at >= since)
    )
    return count or 0
