"""Application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
from app.api.errors import register_error_handlers
from app.config import Settings, load_settings
from app.db import Database
from app.observability.logging import configure_logging
from app.observability.middleware import TraceMiddleware

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or load_settings()
    configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(config)
        app.state.database = database
        logger.info("Application started", extra={"fields": {"app_env": config.app_env}})
        try:
            yield
        finally:
            await database.dispose()

    app = FastAPI(title="AI Customer Support Agent", version="0.1.0", lifespan=lifespan)
    app.add_middleware(TraceMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    return app
