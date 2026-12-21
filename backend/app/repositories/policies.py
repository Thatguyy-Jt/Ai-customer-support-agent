"""Keyword search over policy documents."""

from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import ColumnElement, Text, cast, func, literal_column, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, DocumentChunk

ENGLISH: ColumnElement[Any] = literal_column("'english'")


class PolicyMatch(NamedTuple):
    title: str
    version: int
    section: str
    text: str


async def get_policy_in_effect(session: AsyncSession, title: str, on: date) -> Document | None:
    document: Document | None = await session.scalar(
        select(Document).where(
            Document.title == title, Document.active, Document.effective_from <= on
        )
    )
    return document


async def search_policies(
    session: AsyncSession, query: str, category: str | None, on: date, limit: int
) -> list[PolicyMatch]:
    """Return the sections that share the most words with the query.

    Only documents that are active and in effect on the given date are searched.
    """
    # PostgreSQL parses the text into "a & b". Using "|" matches any of the words.
    all_words = cast(func.plainto_tsquery(ENGLISH, query), Text)
    any_word = cast(func.replace(all_words, "&", "|"), TSQUERY)
    # Words in the heading (A) count for more than words in the text (B).
    heading = func.setweight(
        func.to_tsvector(ENGLISH, DocumentChunk.section), literal_column("'A'")
    )
    body = func.setweight(
        func.to_tsvector(ENGLISH, DocumentChunk.chunk_text), literal_column("'B'")
    )
    words = heading.op("||")(body)

    statement = (
        select(Document.title, Document.version, DocumentChunk.section, DocumentChunk.chunk_text)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.active, Document.effective_from <= on, words.bool_op("@@")(any_word))
        .order_by(
            func.ts_rank(words, any_word).desc(),
            Document.title,
            Document.version,
            DocumentChunk.position,
        )
        .limit(limit)
    )
    if category is not None:
        statement = statement.where(Document.category == category)
    return [PolicyMatch(*row) for row in await session.execute(statement)]
