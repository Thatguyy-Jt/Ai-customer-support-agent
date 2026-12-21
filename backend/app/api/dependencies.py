"""Values that routes need from the application."""

from typing import Annotated

from fastapi import Depends, Header, Request

from app.api.errors import ApiError
from app.config import Settings
from app.db import Database
from app.security.demo_auth import DEMO_USER_HEADER, sign_in_demo_user
from app.security.identity import Caller
from app.services.actions import ActionService
from app.services.conversations import ConversationService


async def get_caller(
    request: Request, demo_user: Annotated[str | None, Header(alias=DEMO_USER_HEADER)] = None
) -> Caller:
    """Return the signed-in user. Every customer route must depend on this."""
    settings: Settings = request.app.state.settings
    database: Database = request.app.state.database
    caller = None
    if settings.demo_auth_enabled and demo_user:
        caller = await sign_in_demo_user(database.sessions, demo_user)
    if caller is None:
        raise ApiError(401, "unauthorized", "Please sign in.")
    return caller


def get_conversations(request: Request) -> ConversationService:
    service: ConversationService = request.app.state.conversations
    return service


def get_actions(request: Request) -> ActionService:
    service: ActionService = request.app.state.actions
    return service


CurrentCaller = Annotated[Caller, Depends(get_caller)]
Conversations = Annotated[ConversationService, Depends(get_conversations)]
Actions = Annotated[ActionService, Depends(get_actions)]
