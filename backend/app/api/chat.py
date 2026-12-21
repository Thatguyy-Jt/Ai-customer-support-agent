"""Chat with the support agent."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import Conversations, CurrentCaller
from app.api.errors import ApiError
from app.observability.trace import current_trace_id
from app.schemas.chat import ChatRequest, ChatResponse, ConversationResponse, MessageView
from app.schemas.common import ErrorResponse
from app.services.conversations import (
    AgentNotConfiguredError,
    ConversationNotFoundError,
    MessageLimitError,
)


def errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": ErrorResponse} for status in statuses}


router = APIRouter(tags=["chat"])


@router.post("/chat", responses=errors(401, 404, 422, 429, 503))
async def chat(
    body: ChatRequest, caller: CurrentCaller, conversations: Conversations
) -> ChatResponse:
    try:
        result = await conversations.send(caller, body.message, body.conversation_id)
    except AgentNotConfiguredError:
        raise ApiError(503, "unavailable", "Chat is not available right now.") from None
    except MessageLimitError:
        raise ApiError(
            429, "too_many_messages", "You have sent too many messages. Please try again later."
        ) from None
    except ConversationNotFoundError:
        raise ApiError(404, "not_found", "The conversation was not found.") from None
    return ChatResponse(
        conversation_id=result.conversation_id,
        reply=result.reply,
        outcome=result.outcome,
        trace_id=current_trace_id(),
    )


@router.get("/conversations/{conversation_id}", responses=errors(401, 404, 422, 503))
async def get_conversation(
    conversation_id: UUID, caller: CurrentCaller, conversations: Conversations
) -> ConversationResponse:
    try:
        messages = await conversations.messages(caller, conversation_id)
    except ConversationNotFoundError:
        raise ApiError(404, "not_found", "The conversation was not found.") from None
    return ConversationResponse(
        conversation_id=conversation_id,
        messages=[MessageView.model_validate(m, from_attributes=True) for m in messages],
        trace_id=current_trace_id(),
    )
