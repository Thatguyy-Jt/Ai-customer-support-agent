"""User queries."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    user: User | None = await session.scalar(select(User).where(User.email == email))
    return user


async def get_user_by_clerk_id(session: AsyncSession, clerk_user_id: str) -> User | None:
    user: User | None = await session.scalar(
        select(User).where(User.clerk_user_id == clerk_user_id)
    )
    return user


async def lock_user(session: AsyncSession, user_id: UUID) -> None:
    """Make other transactions that lock this user wait until this one ends."""
    await session.execute(select(User.id).where(User.id == user_id).with_for_update())
