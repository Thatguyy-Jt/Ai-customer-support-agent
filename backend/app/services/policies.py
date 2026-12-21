"""Search over the store's current policies."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.policies import search_policies
from app.schemas.tools import PassageView, PolicySearchResult

MAX_PASSAGES = 3


async def search_support_policy(
    session: AsyncSession, query: str, category: str | None
) -> PolicySearchResult:
    """Return the closest passages. They may not answer the question."""
    now = datetime.now(UTC)
    matches = await search_policies(session, query, category, on=now.date(), limit=MAX_PASSAGES)
    return PolicySearchResult(
        as_of=now,
        passages=[
            PassageView(
                document=match.title,
                version=match.version,
                section=match.section,
                text=match.text,
            )
            for match in matches
        ],
    )
