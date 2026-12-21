"""Every return rule, including the edges of both windows."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from app.services.eligibility import RULES, ReturnFacts, check_eligibility
from scripts.seed_data.records import POLICIES

DELIVERED = date(2026, 6, 1)
BASE = ReturnFacts(
    item_status="delivered",
    category="apparel",
    reason="wrong_size",
    has_open_request=False,
    delivered_on=DELIVERED,
    policy_version=2,
    today=DELIVERED + timedelta(days=5),
)


@pytest.mark.parametrize(
    ("category", "days", "code"),
    [
        ("apparel", 0, "eligible"),
        ("apparel", 30, "eligible"),
        ("apparel", 31, "window_closed"),
        ("home", 30, "eligible"),
        ("home", 31, "window_closed"),
        ("electronics", 14, "eligible"),
        ("electronics", 15, "window_closed"),
    ],
)
def test_windows(category: str, days: int, code: str) -> None:
    result = check_eligibility(
        replace(BASE, category=category, today=DELIVERED + timedelta(days=days))
    )
    assert result.code == code
    window = 14 if category == "electronics" else 30
    assert result.last_day == DELIVERED + timedelta(days=window)
    assert f"{window}-day" in result.explanation


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"item_status": "returned"}, "already_returned"),
        ({"has_open_request": True}, "already_requested"),
        ({"item_status": "pending"}, "not_delivered"),
        ({"item_status": "shipped"}, "not_delivered"),
        ({"item_status": "cancelled"}, "not_delivered"),
        ({"reason": "damaged"}, "needs_person"),
        ({"reason": "incorrect_item"}, "needs_person"),
        ({"policy_version": 1}, "needs_person"),
        ({"policy_version": 3}, "needs_person"),
        ({"policy_version": None}, "needs_person"),
        ({"delivered_on": None}, "needs_person"),
        ({"category": "gift_card"}, "excluded_category"),
        ({"category": "personal_care"}, "excluded_category"),
    ],
)
def test_other_results(changes: dict[str, object], code: str) -> None:
    result = check_eligibility(replace(BASE, **changes))  # type: ignore[arg-type]
    assert result.code == code
    assert result.explanation
    assert result.last_day is None


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"item_status": "returned", "has_open_request": True}, "already_returned"),
        ({"has_open_request": True, "reason": "damaged"}, "already_requested"),
        ({"item_status": "shipped", "reason": "damaged"}, "not_delivered"),
        ({"reason": "damaged", "category": "gift_card"}, "needs_person"),
        ({"reason": "damaged", "today": date(2027, 1, 1)}, "needs_person"),
        ({"category": "gift_card", "today": date(2027, 1, 1)}, "excluded_category"),
    ],
)
def test_the_first_matching_rule_wins(changes: dict[str, object], code: str) -> None:
    assert check_eligibility(replace(BASE, **changes)).code == code  # type: ignore[arg-type]


def test_the_rules_match_the_policy_text() -> None:
    text = (POLICIES / "returns-v2.md").read_text(encoding="utf-8")
    rules = RULES[2]
    assert f"within {rules.default_days} days of delivery" in text
    assert f"For electronics, the limit is {rules.days_by_category['electronics']} days" in text
    assert "Gift cards and personal care items cannot be returned." in text
