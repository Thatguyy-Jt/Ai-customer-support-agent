"""Values that routes need from the application."""

import logging
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.errors import ApiError
from app.db import Database
from app.models import User
from app.repositories.users import get_user_by_clerk_id
from app.security.clerk import ClerkVerifier, InvalidTokenError, SignInUnavailableError
from app.security.identity import Caller
from app.services.actions import ActionService
from app.services.conversations import ConversationService

logger = logging.getLogger(__name__)

bearer = HTTPBearer(auto_error=False, description="A Clerk session token")


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    """Return the signed-in user, or refuse the request."""
    verifier: ClerkVerifier = request.app.state.verifier
    database: Database = request.app.state.database
    if credentials is None:
        raise ApiError(401, "unauthorized", "Please sign in.")
    try:
        clerk_user_id = await verifier.verify(credentials.credentials)
    except InvalidTokenError as exc:
        # The reason helps whoever runs the API, but is never sent to the caller.
        logger.info("Sign-in refused", extra={"fields": {"reason": str(exc)}})
        raise ApiError(401, "unauthorized", "Please sign in.") from None
    except SignInUnavailableError:
        raise ApiError(
            503, "unavailable", "Sign-in is not available right now. Please try again shortly."
        ) from None
    async with database.sessions() as session:
        user = await get_user_by_clerk_id(session, clerk_user_id)
    if user is None:
        raise ApiError(403, "not_linked", "This account isn't set up for this store yet.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_caller(user: CurrentUser) -> Caller:
    """Return who the request is for. Every customer route must depend on this."""
    return Caller(user_id=user.id, role=user.role)


def get_conversations(request: Request) -> ConversationService:
    service: ConversationService = request.app.state.conversations
    return service


def get_actions(request: Request) -> ActionService:
    service: ActionService = request.app.state.actions
    return service


CurrentCaller = Annotated[Caller, Depends(get_caller)]
Conversations = Annotated[ConversationService, Depends(get_conversations)]
Actions = Annotated[ActionService, Depends(get_actions)]
