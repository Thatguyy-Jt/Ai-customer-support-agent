"""Return rules. Plain logic with no database access and no model."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

ReturnReason = Literal[
    "changed_mind", "wrong_size", "not_as_described", "damaged", "incorrect_item", "other"
]
EligibilityCode = Literal[
    "eligible",
    "already_returned",
    "already_requested",
    "not_delivered",
    "needs_person",
    "excluded_category",
    "window_closed",
]


@dataclass(frozen=True)
class ReturnRules:
    default_days: int
    days_by_category: Mapping[str, int] = field(default_factory=dict)
    excluded_categories: frozenset[str] = frozenset()


# One entry per version of the Returns Policy. These must match the policy's text.
# A version without an entry is always sent to a person.
RULES: Mapping[int, ReturnRules] = {
    2: ReturnRules(
        default_days=30,
        days_by_category={"electronics": 14},
        excluded_categories=frozenset({"gift_card", "personal_care"}),
    ),
}


@dataclass(frozen=True)
class ReturnFacts:
    item_status: str
    category: str
    reason: ReturnReason
    has_open_request: bool
    delivered_on: date | None
    policy_version: int | None
    today: date


@dataclass(frozen=True)
class Eligibility:
    code: EligibilityCode
    explanation: str
    # The last day a return can be requested, when there is one.
    last_day: date | None = None


def check_eligibility(facts: ReturnFacts) -> Eligibility:
    """Decide whether an item can be returned. The first matching rule wins."""
    if facts.item_status == "returned":
        return Eligibility("already_returned", "This item has already been returned.")
    if facts.has_open_request:
        return Eligibility("already_requested", "This item already has a return request.")
    if facts.item_status != "delivered":
        return Eligibility("not_delivered", "This item has not been delivered.")
    if facts.reason in ("damaged", "incorrect_item"):
        return Eligibility(
            "needs_person",
            "Damaged and incorrect items are reviewed by the support team, not returned "
            "through a return request.",
        )
    rules = RULES.get(facts.policy_version) if facts.policy_version is not None else None
    if rules is None or facts.delivered_on is None:
        return Eligibility(
            "needs_person", "This cannot be checked automatically. The support team can help."
        )
    if facts.category in rules.excluded_categories:
        return Eligibility("excluded_category", "Items of this kind cannot be returned.")

    # The delivery day is day 0.
    days = rules.days_by_category.get(facts.category, rules.default_days)
    last_day = facts.delivered_on + timedelta(days=days)
    if facts.today > last_day:
        return Eligibility(
            "window_closed", f"The {days}-day return window for this item has ended.", last_day
        )
    return Eligibility(
        "eligible",
        f"This item is within its {days}-day return window. It must be unused and in its "
        "original packaging.",
        last_day,
    )
