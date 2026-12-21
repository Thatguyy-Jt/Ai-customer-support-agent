"""Versioned policy documents and their sections."""

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, one_of


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        one_of("category", ("returns", "shipping", "faq")),
        UniqueConstraint("title", "version"),
        # Only one version of each document can be active.
        Index("uq_documents_active_title", "title", unique=True, postgresql_where=text("active")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    title: Mapped[str]
    version: Mapped[int]
    category: Mapped[str]
    effective_from: Mapped[date]
    active: Mapped[bool]


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "position"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int]
    section: Mapped[str]
    chunk_text: Mapped[str]
