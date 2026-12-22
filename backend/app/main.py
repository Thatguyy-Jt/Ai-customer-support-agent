"""Application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.orchestrator import Agent
from app.api import actions, chat, health, me
from app.api.errors import register_error_handlers
from app.config import Settings, load_settings
from app.db import Database
from app.observability.logging import configure_logging
from app.observability.middleware import TraceMiddleware
from app.observability.trace import TRACE_HEADER
from app.providers.claude import ClaudeClient, ModelClient
from app.security.clerk import ClerkVerifier
from app.services.actions import ActionService
from app.services.conversations import ConversationService
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    model: ModelClient | None = None,
    verifier: ClerkVerifier | None = None,
) -> FastAPI:
    """Build the API. Tests pass a fake model and verifier so they never go online."""
    config = settings or load_settings()
    configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(config)
        client = model
        if client is None and config.anthropic_api_key:
            client = ClaudeClient(config, config.anthropic_api_key.get_secret_value())
        sign_in = verifier or ClerkVerifier(config)
        agent = None
        if client is not None:
            registry = ToolRegistry(database.sessions, config.tool_timeout_seconds)
            agent = Agent(client, registry, config)
        app.state.settings = config
        app.state.database = database
        app.state.verifier = sign_in
        app.state.conversations = ConversationService(database.sessions, agent, config)
        app.state.actions = ActionService(database.sessions)
        if config.clerk_issuer is None:
            logger.warning("CLERK_ISSUER is not set, so nobody can sign in")
        if agent is None:
            logger.warning("ANTHROPIC_API_KEY is not set, so chat is unavailable")
        logger.info("Application started", extra={"fields": {"app_env": config.app_env}})
        try:
            yield
        finally:
            if client is not None:
                await client.close()
            await sign_in.close()
            await database.dispose()

    app = FastAPI(title="AI Customer Support Agent", version="0.1.0", lifespan=lifespan)
    app.add_middleware(TraceMiddleware)
    # Added last so that it is outermost: every error response needs these headers too.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.allowed_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=[TRACE_HEADER],
    )
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(me.router)
    app.include_router(chat.router)
    app.include_router(actions.router)
    return app
