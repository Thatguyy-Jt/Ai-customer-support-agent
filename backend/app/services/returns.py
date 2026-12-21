"""Checks, prepares, and creates return requests."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, OrderItem, PendingAction, ReturnRequest
from app.repositories.policies import get_policy_in_effect
from app.repositories.returns import (
    get_item_for_user,
    list_requests_for_user,
    next_return_reference,
)
from app.schemas.tools import (
    Decision,
    EligibilityResult,
    EligibilityView,
    PreparedResult,
    Proposal,
)
from app.security.identity import Caller
from app.services.eligibility import Eligibility, ReturnFacts, ReturnReason, check_eligibility

RETURNS_POLICY = "Returns Policy"

REASON_LABELS: dict[ReturnReason, str] = {
    "changed_mind": "Changed my mind",
    "wrong_size": "Wrong size",
    "not_as_described": "Not as described",
    "damaged": "Damaged",
    "incorrect_item": "Incorrect item",
    "other": "Other",
}


class NotEligibleError(RuntimeError):
    """The item can no longer be returned."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class _Assessment:
    item: OrderItem
    order_reference: str
    policy: Document | None
    eligibility: Eligibility


async def _assess(
    session: AsyncSession, caller: Caller, item_id: UUID, reason: ReturnReason, today: date
) -> _Assessment | None:
    """Gather the facts and apply the rules. None means the caller has no such item."""
    owned = await get_item_for_user(session, caller.user_id, item_id)
    if owned is None:
        return None
    requests = await list_requests_for_user(session, caller.user_id, [item_id])
    policy = await get_policy_in_effect(session, RETURNS_POLICY, today)
    eligibility = check_eligibility(
        ReturnFacts(
            item_status=owned.item.item_status,
            category=owned.item.category,
            reason=reason,
            has_open_request=any(request.status != "rejected" for request in requests),
            delivered_on=(
                owned.delivered_at.astimezone(UTC).date() if owned.delivered_at else None
            ),
            policy_version=policy.version if policy else None,
            today=today,
        )
    )
    return _Assessment(owned.item, owned.order_reference, policy, eligibility)


def _view(assessment: _Assessment) -> EligibilityView:
    return EligibilityView(
        item=assessment.item.name,
        eligible=assessment.eligibility.code == "eligible",
        code=assessment.eligibility.code,
        explanation=assessment.eligibility.explanation,
        last_day=assessment.eligibility.last_day,
        policy=assessment.policy.title if assessment.policy else None,
        policy_version=assessment.policy.version if assessment.policy else None,
    )


def _decision(assessment: _Assessment, reason: ReturnReason) -> Decision:
    return Decision(
        order_item_id=assessment.item.id,
        reason=reason,
        code=assessment.eligibility.code,
        policy_version=assessment.policy.version if assessment.policy else None,
    )


async def check_return_eligibility(
    session: AsyncSession, caller: Caller, item_id: UUID, reason: ReturnReason
) -> EligibilityResult | None:
    now = datetime.now(UTC)
    assessment = await _assess(session, caller, item_id, reason, now.date())
    if assessment is None:
        return None
    return EligibilityResult(
        as_of=now, eligibility=_view(assessment), decision=_decision(assessment, reason)
    )


async def prepare_return_request(
    session: AsyncSession, caller: Caller, item_id: UUID, reason: ReturnReason
) -> PreparedResult | None:
    """Describe the request for the customer to confirm. Nothing is written."""
    now = datetime.now(UTC)
    assessment = await _assess(session, caller, item_id, reason, now.date())
    if assessment is None:
        return None
    view, decision = _view(assessment), _decision(assessment, reason)
    if not view.eligible:
        return PreparedResult(
            source="return_rules", as_of=now, prepared=False, eligibility=view, decision=decision
        )
    summary = (
        "Return request\n"
        f"Item: {assessment.item.name} x {assessment.item.quantity} "
        f"(order {assessment.order_reference})\n"
        f"Reason: {REASON_LABELS[reason]}\n"
        "By confirming, you say that the item is unused and in its original packaging.\n"
        "The support team will review the request. No refund has been approved."
    )
    return PreparedResult(
        source="return_rules",
        as_of=now,
        prepared=True,
        summary=summary,
        eligibility=view,
        decision=decision,
        proposal=Proposal(
            kind="return_request",
            summary=summary,
            details={"order_item_id": str(item_id), "reason": reason},
        ),
    )


async def create_return_request(
    session: AsyncSession, caller: Caller, action: PendingAction, now: datetime
) -> ReturnRequest:
    """Create the confirmed request. Everything is checked again first."""
    item_id = UUID(action.details["order_item_id"])
    reason = cast(ReturnReason, action.details["reason"])
    assessment = await _assess(session, caller, item_id, reason, now.date())
    if assessment is None:
        raise NotEligibleError("not_found")
    if assessment.eligibility.code != "eligible" or assessment.policy is None:
        raise NotEligibleError(assessment.eligibility.code)
    request = ReturnRequest(
        id=uuid4(),
        reference=await next_return_reference(session),
        order_item_id=item_id,
        reason=reason,
        status="pending_review",
        policy_document_id=assessment.policy.id,
        policy_version=assessment.policy.version,
        idempotency_key=action.id,
        confirmed_at=now,
    )
    session.add(request)
    await session.flush()
    return request
