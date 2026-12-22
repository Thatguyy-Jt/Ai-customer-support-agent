"""Chat with the support agent."""

from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import Conversations, CurrentCaller
from app.api.errors import ApiError, documented_errors
from app.models import PendingAction
from app.observability.trace import current_trace_id
from app.schemas.actions import PendingActionView
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationSummaryView,
    MessageView,
)
from app.services.conversations import (
    AgentNotConfiguredError,
    ConversationNotFoundError,
    MessageLimitError,
)

router = APIRouter(tags=["chat"])


def _view(action: PendingAction | None) -> PendingActionView | None:
    return PendingActionView.model_validate(action, from_attributes=True) if action else None


@router.post("/chat", responses=documented_errors(401, 403, 404, 422, 429, 503))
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
        pending_action=_view(result.pending_action),
        trace_id=current_trace_id(),
    )


@router.get("/conversations", responses=documented_errors(401, 403, 503))
async def list_conversations(
    caller: CurrentCaller, conversations: Conversations
) -> ConversationListResponse:
    recent = await conversations.list_recent(caller)
    return ConversationListResponse(
        conversations=[
            ConversationSummaryView.model_validate(item, from_attributes=True) for item in recent
        ],
        trace_id=current_trace_id(),
    )


@router.get(
    "/conversations/{conversation_id}", responses=documented_errors(401, 403, 404, 422, 503)
)
async def get_conversation(
    conversation_id: UUID, caller: CurrentCaller, conversations: Conversations
) -> ConversationResponse:
    try:
        messages, action = await conversations.read(caller, conversation_id)
    except ConversationNotFoundError:
        raise ApiError(404, "not_found", "The conversation was not found.") from None
    return ConversationResponse(
        conversation_id=conversation_id,
        messages=[MessageView.model_validate(m, from_attributes=True) for m in messages],
        pending_action=_view(action),
        trace_id=current_trace_id(),
    )
