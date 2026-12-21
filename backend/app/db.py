"""Database engine, sessions, and connectivity check."""

import asyncio

import asyncpg
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings

# asyncpg errors raised while connecting are not always wrapped by SQLAlchemy.
DATABASE_ERRORS = (SQLAlchemyError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError)


def create_engine(settings: Settings) -> AsyncEngine:
    """Create an engine. No connection is opened until it is first used."""
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"timeout": settings.db_connect_timeout_seconds},
    )


class Database:
    def __init__(self, settings: Settings) -> None:
        self._timeout = settings.db_connect_timeout_seconds
        self._engine = create_engine(settings)
        self.sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self._engine, expire_on_commit=False
        )

    async def ping(self) -> None:
        """Raise if the database does not answer within the timeout."""
        async with asyncio.timeout(self._timeout), self._engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        await self._engine.dispose()
