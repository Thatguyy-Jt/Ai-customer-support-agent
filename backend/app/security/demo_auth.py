"""TEMPORARY sign-in for local demos. Clerk replaces this in Phase 7.

There is no password: whoever can reach the API can act as any demo user. It is off
by default, and the settings refuse to turn it on in production.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.users import get_user_by_email
from app.security.identity import Caller

DEMO_USER_HEADER = "X-Demo-User"


async def sign_in_demo_user(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> Caller | None:
    # The null character is not valid in PostgreSQL text.
    if "\x00" in email:
        return None
    async with sessions() as session:
        user = await get_user_by_email(session, email)
    return Caller(user_id=user.id, role=user.role) if user else None
