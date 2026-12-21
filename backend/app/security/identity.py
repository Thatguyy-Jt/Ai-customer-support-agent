"""The verified user a request is made for."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Caller:
    """Build this only from a verified identity, never from tool arguments."""

    user_id: UUID
    role: str
