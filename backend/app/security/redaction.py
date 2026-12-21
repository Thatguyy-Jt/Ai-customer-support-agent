"""Removes personal details from values before they are stored."""

import re
from typing import Any

EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
# Seven or more digits, with common separators. References such as ORD-2048 are kept.
PHONE = re.compile(r"(?<![\w-])\+?\d(?:[\s().-]{0,2}\d){6,}(?!\w)")


def redact(value: Any) -> Any:
    """Replace emails and phone numbers in text, including inside lists and objects."""
    if isinstance(value, str):
        # PostgreSQL cannot store null characters.
        value = value.replace("\x00", " ")
        return PHONE.sub("[phone]", EMAIL.sub("[email]", value))
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
