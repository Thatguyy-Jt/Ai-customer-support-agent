"""Confirms and cancels prepared actions.

This is the only place where return requests and tickets are created. The model
has no way to call it.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Message, PendingAction
from app.repositories.actions import get_action_for_user
from app.repositories.users import lock_user
from app.schemas.tools import ActionKind
from app.security.identity import Caller
from app.services.audit import record_audit
from app.services.returns import NotEligibleError, create_return_request
from app.services.tickets import create_support_ticket

RefusalCode = Literal["expired", "not_pending", "not_eligible"]

# The status every new record starts with, and what the customer is told about it.
NEW_STATUS: dict[ActionKind, str] = {"return_request": "pending_review", "support_ticket": "open"}
CONFIRMED_MESSAGES: dict[ActionKind, str] = {
    "return_request": (
        "Your return request {reference} has been submitted and is waiting for review. "
        "No refund has been approved yet."
    ),
    "support_ticket": (
        "Support ticket {reference} is open. A member of the support team will review it."
    ),
}


class ActionNotFoundError(LookupError):
    """There is no such action, or it belongs to someone else."""


class ActionRefusedError(RuntimeError):
    def __init__(self, code: RefusalCode) -> None:
        super().__init__(code)
        self.code: RefusalCode = code


@dataclass(frozen=True)
class ConfirmedAction:
    kind: ActionKind
    reference: str
    record_status: str
    message: str


def _confirmed(kind: ActionKind, reference: str) -> ConfirmedAction:
    message = CONFIRMED_MESSAGES[kind].format(reference=reference)
    return ConfirmedAction(kind, reference, NEW_STATUS[kind], message)


class ActionService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def confirm(self, caller: Caller, action_id: UUID) -> ConfirmedAction:
        """Create the record once. Confirming again returns the same result."""
        now = datetime.now(UTC)
        refusal: RefusalCode
        async with self._sessions.begin() as session:
            action = await self._load(session, caller, action_id)
            kind = cast(ActionKind, action.kind)
            if action.status == "confirmed" and action.result_reference:
                return _confirmed(kind, action.result_reference)

            reason: str
            if action.status != "pending":
                refusal = "not_pending"
                reason = refusal
            elif action.expires_at <= now:
                refusal = "expired"
                reason = refusal
            else:
                try:
                    return await self._create(session, caller, action, kind, now)
                except NotEligibleError as exc:
                    refusal = "not_eligible"
                    reason = exc.code
            record_audit(
                session,
                caller,
                "action_confirm",
                "pending_action",
                action.id,
                "refused",
                kind=kind,
                reason=reason,
            )
        # Raised after the transaction, so that the audit event is kept.
        raise ActionRefusedError(refusal)

    async def cancel(self, caller: Caller, action_id: UUID) -> ActionKind:
        now = datetime.now(UTC)
        async with self._sessions.begin() as session:
            action = await self._load(session, caller, action_id)
            if action.status != "pending":
                raise ActionRefusedError("not_pending")
            if action.expires_at <= now:
                raise ActionRefusedError("expired")
            action.status = "cancelled"
            action.resolved_at = now
            record_audit(
                session,
                caller,
                "action_cancel",
                "pending_action",
                action.id,
                "cancelled",
                kind=action.kind,
            )
            return cast(ActionKind, action.kind)

    async def _load(self, session: AsyncSession, caller: Caller, action_id: UUID) -> PendingAction:
        # The lock makes simultaneous confirmations by this customer take turns.
        await lock_user(session, caller.user_id)
        action = await get_action_for_user(session, caller.user_id, action_id)
        if action is None:
            raise ActionNotFoundError
        return action

    async def _create(
        self,
        session: AsyncSession,
        caller: Caller,
        action: PendingAction,
        kind: ActionKind,
        now: datetime,
    ) -> ConfirmedAction:
        """Write the record, the action's status, the message, and the audit event."""
        if kind == "return_request":
            request = await create_return_request(session, caller, action, now)
            record_id, reference, status = request.id, request.reference, request.status
            details = {"policy_version": request.policy_version, "reason": request.reason}
        else:
            ticket = await create_support_ticket(session, caller, action)
            record_id, reference, status = ticket.id, ticket.reference, ticket.status
            details = {"priority": ticket.priority}

        confirmed = _confirmed(kind, reference)
        action.status = "confirmed"
        action.resolved_at = now
        action.result_reference = reference
        session.add(
            Message(
                conversation_id=action.conversation_id,
                role="assistant",
                content=confirmed.message,
            )
        )
        record_audit(
            session,
            caller,
            f"{kind}_created",
            kind,
            record_id,
            status,
            pending_action_id=str(action.id),
            **details,
        )
        return confirmed
