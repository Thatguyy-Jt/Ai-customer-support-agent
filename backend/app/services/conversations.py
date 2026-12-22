"""Chat: saves messages, runs the agent, and saves what it did."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.orchestrator import Agent, AgentResult, ChatTurn, Outcome
from app.config import Settings
from app.models import AgentRun, Conversation, Message, PendingAction, ToolCall
from app.observability.trace import current_trace_id
from app.repositories.actions import get_current_action_for_user, replace_pending_actions
from app.repositories.conversations import (
    count_user_messages_since,
    get_conversation_for_user,
    list_conversations_for_user,
    list_messages_for_user,
)
from app.repositories.users import lock_user
from app.security.identity import Caller
from app.services.audit import record_audit

LIST_LIMIT = 50
TITLE_LENGTH = 60


class ConversationNotFoundError(LookupError):
    """There is no such conversation, or it belongs to someone else."""


class MessageLimitError(RuntimeError):
    """The user has sent too many messages in the last hour."""


class AgentNotConfiguredError(RuntimeError):
    """There is no Anthropic API key."""


@dataclass(frozen=True)
class ChatReply:
    conversation_id: UUID
    reply: str
    outcome: Outcome
    pending_action: PendingAction | None


@dataclass(frozen=True)
class ConversationSummary:
    id: UUID
    title: str
    last_message_at: datetime


def make_title(first_message: str) -> str:
    """Shorten a message to one line."""
    text = " ".join(first_message.split())
    return text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1].rstrip() + "…"


class ConversationService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], agent: Agent | None, settings: Settings
    ) -> None:
        self._sessions = sessions
        self._agent = agent
        self._settings = settings

    async def send(self, caller: Caller, text: str, conversation_id: UUID | None) -> ChatReply:
        if self._agent is None:
            raise AgentNotConfiguredError
        # Saved first, so the message is kept even if the run fails.
        conversation_id, history = await self._save_message(caller, text, conversation_id)
        # No database connection is held while the agent works.
        result = await self._agent.run(caller, history)
        action = await self._save_result(caller, conversation_id, result)
        return ChatReply(conversation_id, result.reply, result.outcome, action)

    async def list_recent(self, caller: Caller) -> list[ConversationSummary]:
        async with self._sessions() as session:
            rows = await list_conversations_for_user(session, caller.user_id, LIST_LIMIT)
        return [ConversationSummary(id_, make_title(first), last) for id_, first, last in rows]

    async def read(
        self, caller: Caller, conversation_id: UUID
    ) -> tuple[list[Message], PendingAction | None]:
        """Return the messages and the action that waits for confirmation, if any."""
        async with self._sessions() as session:
            if not await get_conversation_for_user(session, caller.user_id, conversation_id):
                raise ConversationNotFoundError
            messages = await list_messages_for_user(session, caller.user_id, conversation_id)
            action = await get_current_action_for_user(
                session, caller.user_id, conversation_id, datetime.now(UTC)
            )
            return messages, action

    async def _save_message(
        self, caller: Caller, text: str, conversation_id: UUID | None
    ) -> tuple[UUID, list[ChatTurn]]:
        async with self._sessions.begin() as session:
            # The lock stops simultaneous messages from slipping past the limit.
            await lock_user(session, caller.user_id)
            hour_ago = datetime.now(UTC) - timedelta(hours=1)
            sent = await count_user_messages_since(session, caller.user_id, hour_ago)
            if sent >= self._settings.chat_messages_per_hour:
                raise MessageLimitError

            if conversation_id is None:
                conversation_id = uuid4()
                session.add(Conversation(id=conversation_id, user_id=caller.user_id, status="open"))
            elif not await get_conversation_for_user(session, caller.user_id, conversation_id):
                raise ConversationNotFoundError
            # There are no ORM relationships, so parents are written explicitly first.
            await session.flush()
            session.add(Message(conversation_id=conversation_id, role="user", content=text))
            await session.flush()
            messages = await list_messages_for_user(
                session, caller.user_id, conversation_id, self._settings.agent_history_messages
            )

        turns = [ChatTurn(cast(Literal["user", "assistant"], m.role), m.content) for m in messages]
        # Trimming can leave a reply first, but the model needs a user message there.
        while turns[0].role != "user":
            turns.pop(0)
        return conversation_id, turns

    async def _save_result(
        self, caller: Caller, conversation_id: UUID, result: AgentResult
    ) -> PendingAction | None:
        """Save the run and return the action that now waits for confirmation, if any."""
        run_id = uuid4()
        now = datetime.now(UTC)
        async with self._sessions.begin() as session:
            # Taking turns with confirmations keeps the pending action consistent.
            await lock_user(session, caller.user_id)
            session.add(
                AgentRun(
                    id=run_id,
                    conversation_id=conversation_id,
                    outcome=result.outcome,
                    model=result.model,
                    prompt_version=result.prompt_version,
                    tool_schema_version=result.tool_schema_version,
                    steps=result.steps,
                    input_tokens=result.usage.input_tokens,
                    output_tokens=result.usage.output_tokens,
                    cache_read_tokens=result.usage.cache_read_tokens,
                    cache_write_tokens=result.usage.cache_write_tokens,
                    estimated_cost_usd=result.estimated_cost_usd,
                    duration_ms=result.duration_ms,
                    trace_id=current_trace_id(),
                )
            )
            await session.flush()
            session.add_all(
                ToolCall(
                    conversation_id=conversation_id,
                    run_id=run_id,
                    tool_name=call.name,
                    arguments=call.arguments,
                    outcome=call.outcome,
                    duration_ms=call.duration_ms,
                )
                for call in result.tool_calls
            )
            session.add(
                Message(
                    conversation_id=conversation_id,
                    run_id=run_id,
                    role="assistant",
                    content=result.reply,
                )
            )
            for decision in result.decisions:
                record_audit(
                    session,
                    caller,
                    "return_eligibility_check",
                    "order_item",
                    decision.order_item_id,
                    decision.code,
                    reason=decision.reason,
                    policy_version=decision.policy_version,
                )
            if result.proposal:
                await replace_pending_actions(session, caller.user_id, conversation_id, now)
                action = PendingAction(
                    id=uuid4(),
                    conversation_id=conversation_id,
                    user_id=caller.user_id,
                    kind=result.proposal.kind,
                    details=result.proposal.details,
                    summary=result.proposal.summary,
                    status="pending",
                    expires_at=now + timedelta(minutes=self._settings.action_expiry_minutes),
                )
                session.add(action)
                record_audit(
                    session,
                    caller,
                    "action_prepare",
                    "pending_action",
                    action.id,
                    "pending",
                    kind=action.kind,
                )
                return action
            return await get_current_action_for_user(session, caller.user_id, conversation_id, now)
