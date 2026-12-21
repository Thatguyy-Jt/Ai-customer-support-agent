"""Chat: saves messages, runs the agent, and saves what it did."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.orchestrator import Agent, AgentResult, ChatTurn, Outcome
from app.config import Settings
from app.models import AgentRun, Conversation, Message, ToolCall
from app.observability.trace import current_trace_id
from app.repositories.conversations import (
    count_user_messages_since,
    get_conversation_for_user,
    list_messages_for_user,
)
from app.repositories.users import lock_user
from app.security.identity import Caller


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
        await self._save_result(conversation_id, result)
        return ChatReply(conversation_id, result.reply, result.outcome)

    async def messages(self, caller: Caller, conversation_id: UUID) -> list[Message]:
        async with self._sessions() as session:
            if not await get_conversation_for_user(session, caller.user_id, conversation_id):
                raise ConversationNotFoundError
            return await list_messages_for_user(session, caller.user_id, conversation_id)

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

    async def _save_result(self, conversation_id: UUID, result: AgentResult) -> None:
        run_id = uuid4()
        async with self._sessions.begin() as session:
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
