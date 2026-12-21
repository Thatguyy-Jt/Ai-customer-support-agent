"""Alembic environment. Connects with the application's own settings."""

import asyncio

from alembic import context
from sqlalchemy import Connection

from app.config import load_settings
from app.db import create_engine
from app.models.base import Base
from app.observability.logging import configure_logging


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    settings = load_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported.")

asyncio.run(run_online())
