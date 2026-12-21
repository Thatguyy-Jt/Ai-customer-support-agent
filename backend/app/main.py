"""Application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agents.orchestrator import Agent
from app.api import actions, chat, health
from app.api.errors import register_error_handlers
from app.config import Settings, load_settings
from app.db import Database
from app.observability.logging import configure_logging
from app.observability.middleware import TraceMiddleware
from app.providers.claude import ClaudeClient, ModelClient
from app.services.actions import ActionService
from app.services.conversations import ConversationService
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, model: ModelClient | None = None) -> FastAPI:
    """Build the API. Tests pass a fake model so that they never call Claude."""
    config = settings or load_settings()
    configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(config)
        client = model
        if client is None and config.anthropic_api_key:
            client = ClaudeClient(config, config.anthropic_api_key.get_secret_value())
        agent = None
        if client is not None:
            registry = ToolRegistry(database.sessions, config.tool_timeout_seconds)
            agent = Agent(client, registry, config)
        app.state.settings = config
        app.state.database = database
        app.state.conversations = ConversationService(database.sessions, agent, config)
        app.state.actions = ActionService(database.sessions)
        if config.demo_auth_enabled:
            logger.warning("Demo sign-in is on: anyone who can reach the API can use any account")
        if agent is None:
            logger.warning("ANTHROPIC_API_KEY is not set, so chat is unavailable")
        logger.info("Application started", extra={"fields": {"app_env": config.app_env}})
        try:
            yield
        finally:
            if client is not None:
                await client.close()
            await database.dispose()

    app = FastAPI(title="AI Customer Support Agent", version="0.1.0", lifespan=lifespan)
    app.add_middleware(TraceMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(actions.router)
    return app
