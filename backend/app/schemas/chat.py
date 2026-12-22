"""Requests and responses of the chat API."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.schemas.actions import PendingActionView
from app.schemas.tools import clean_text


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, BeforeValidator(clean_text)] = Field(min_length=1, max_length=2000)
    conversation_id: UUID | None = None


class ChatResponse(BaseModel):
    conversation_id: UUID
    reply: str
    # Anything other than "answered" means the reply is a fixed, safe message.
    outcome: Literal["answered", "limit_reached", "refused", "unavailable", "failed"]
    # Waiting for the customer to confirm or cancel it.
    pending_action: PendingActionView | None
    trace_id: str


class MessageView(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class ConversationSummaryView(BaseModel):
    id: UUID
    title: str
    last_message_at: datetime


class ConversationListResponse(BaseModel):
    conversations: list[ConversationSummaryView]
    trace_id: str


class ConversationResponse(BaseModel):
    conversation_id: UUID
    messages: list[MessageView]
    pending_action: PendingActionView | None
    trace_id: str
