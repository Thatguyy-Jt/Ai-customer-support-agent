"""The tools offered to the agent.

Names, descriptions, and schemas shape how the model behaves. Re-run the evals
after changing them.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.tools import (
    OrderStatusInput,
    PolicySearchInput,
    TicketStatusInput,
    ToolInput,
    ToolSuccess,
)
from app.security.identity import Caller
from app.services.orders import get_order_status
from app.services.policies import search_support_policy
from app.services.tickets import get_ticket_status

# Change this whenever a tool's name, description, or schema changes.
TOOL_SCHEMA_VERSION = "1"

# Strict tool schemas do not support these. The input models still enforce them.
UNSUPPORTED_KEYWORDS = {"minLength", "maxLength"}

# A handler returns None when there is no such record for the caller.
Handler = Callable[[AsyncSession, Caller, Any], Awaitable[ToolSuccess | None]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[ToolInput]
    handler: Handler
    not_found_message: str = "Nothing was found."

    def definition(self) -> dict[str, Any]:
        """Describe the tool in the form the Claude API expects."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": _without_unsupported(self.input_model.model_json_schema()),
        }


def _without_unsupported(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {
            key: _without_unsupported(value)
            for key, value in schema.items()
            if key not in UNSUPPORTED_KEYWORDS
        }
    if isinstance(schema, list):
        return [_without_unsupported(value) for value in schema]
    return schema


async def _order_status(
    session: AsyncSession, caller: Caller, arguments: OrderStatusInput
) -> ToolSuccess | None:
    return await get_order_status(session, caller, arguments.order_reference)


async def _ticket_status(
    session: AsyncSession, caller: Caller, arguments: TicketStatusInput
) -> ToolSuccess | None:
    return await get_ticket_status(session, caller, arguments.ticket_reference)


async def _policy_search(
    session: AsyncSession, caller: Caller, arguments: PolicySearchInput
) -> ToolSuccess | None:
    return await search_support_policy(session, arguments.query, arguments.category)


TOOLS = (
    Tool(
        name="get_order_status",
        description=(
            "Look up one of the signed-in customer's orders. Call this whenever they ask about "
            "the status, contents, delivery, or tracking of an order. If they have not given an "
            "order reference, ask for it. Never guess one."
        ),
        input_model=OrderStatusInput,
        handler=_order_status,
        not_found_message="No matching order was found for this customer.",
    ),
    Tool(
        name="get_ticket_status",
        description=(
            "Look up one of the signed-in customer's support tickets. Call this when they ask "
            "about an existing ticket and have given its reference. If they have not, ask for it."
        ),
        input_model=TicketStatusInput,
        handler=_ticket_status,
        not_found_message="No matching ticket was found for this customer.",
    ),
    Tool(
        name="search_support_policy",
        description=(
            "Search the store's current policies. Call this before answering any question about "
            "returns, shipping, payments, or changing or cancelling an order. Cite the document, "
            "section, and version you use. Results are the closest matches and may not answer "
            "the question. If they do not, say you are not sure instead of guessing. Leave out "
            "category unless the topic is clear."
        ),
        input_model=PolicySearchInput,
        handler=_policy_search,
    ),
)
