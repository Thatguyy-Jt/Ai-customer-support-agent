"""Inputs and results of the agent's tools."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.services.eligibility import EligibilityCode, ReturnReason

ActionKind = Literal["return_request", "support_ticket"]
TicketTopic = Literal[
    "suspected_fraud",
    "damaged_item",
    "incorrect_item",
    "missing_parcel",
    "return_exception",
    "order_change",
    "delivery",
    "other",
]


def _clean_reference(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


def clean_text(value: object) -> object:
    # PostgreSQL text cannot hold null characters.
    return value.replace("\x00", " ").strip() if isinstance(value, str) else value


class ToolInput(BaseModel):
    """Arguments chosen by the model. None of them may identify the customer."""

    model_config = ConfigDict(extra="forbid", strict=True)


class OrderStatusInput(ToolInput):
    order_reference: Annotated[str, BeforeValidator(_clean_reference)] = Field(
        pattern=r"^ORD-[0-9]{4,10}$",
        description="The order reference the customer gave, such as ORD-2048.",
    )


class TicketStatusInput(ToolInput):
    ticket_reference: Annotated[str, BeforeValidator(_clean_reference)] = Field(
        pattern=r"^TCK-[0-9]{4,10}$",
        description="The ticket reference the customer gave, such as TCK-1001.",
    )


class PolicySearchInput(ToolInput):
    query: Annotated[str, BeforeValidator(clean_text)] = Field(
        min_length=1,
        max_length=300,
        description="What the customer wants to know, in a few words. At most 300 characters.",
    )
    category: Literal["returns", "shipping", "faq"] | None = Field(
        default=None, description="Limit the search to one kind of document."
    )


class ReturnInput(ToolInput):
    # IDs arrive as JSON text, which strict mode would refuse.
    order_item_id: Annotated[UUID, Field(strict=False)] = Field(
        description="The item's id from get_order_status. Not an order reference or a SKU."
    )
    reason: ReturnReason = Field(description="The customer's reason. Ask if they have not said.")


class TicketInput(ToolInput):
    topic: TicketTopic = Field(description="The closest match for what the customer needs.")
    summary: Annotated[str, BeforeValidator(clean_text)] = Field(
        min_length=1,
        max_length=1000,
        description=(
            "What happened and what the customer needs, using only what they told you or a tool "
            "returned. Include the order reference if there is one. At most 1000 characters."
        ),
    )


class ReturnRequestView(BaseModel):
    reference: str
    status: str


class OrderItemView(BaseModel):
    id: UUID
    name: str
    category: str
    quantity: int
    status: str
    return_request: ReturnRequestView | None


class ShipmentView(BaseModel):
    carrier: str
    tracking_ref: str
    status: str
    estimated_delivery: date
    delivered_at: datetime | None


class OrderView(BaseModel):
    reference: str
    status: str
    placed_at: datetime
    total: Decimal
    currency: str
    items: list[OrderItemView]
    shipments: list[ShipmentView]


class TicketView(BaseModel):
    reference: str
    topic: str
    status: str
    created_at: datetime


class PassageView(BaseModel):
    document: str
    version: int
    section: str
    text: str


class Proposal(BaseModel):
    """An action for the customer to confirm. The conversation service saves it."""

    kind: ActionKind
    summary: str
    details: dict[str, Any]


class Decision(BaseModel):
    """An eligibility result to record in the audit trail."""

    order_item_id: UUID
    reason: ReturnReason
    code: EligibilityCode
    policy_version: int | None


class ToolSuccess(BaseModel):
    ok: Literal[True] = True
    source: str
    as_of: datetime
    # For the application only. The model never sees these two.
    proposal: Proposal | None = Field(default=None, exclude=True)
    decision: Decision | None = Field(default=None, exclude=True)


class OrderResult(ToolSuccess):
    source: Literal["order_service"] = "order_service"
    order: OrderView


class TicketResult(ToolSuccess):
    source: Literal["ticket_service"] = "ticket_service"
    ticket: TicketView


class PolicySearchResult(ToolSuccess):
    source: Literal["policy_documents"] = "policy_documents"
    passages: list[PassageView]


class EligibilityView(BaseModel):
    item: str
    eligible: bool
    code: EligibilityCode
    explanation: str
    last_day: date | None
    policy: str | None
    policy_version: int | None


class EligibilityResult(ToolSuccess):
    source: Literal["return_rules"] = "return_rules"
    eligibility: EligibilityView


class PreparedResult(ToolSuccess):
    """What was prepared. Nothing has been submitted at this point."""

    source: Literal["return_rules", "ticket_service"]
    prepared: bool
    submitted: Literal[False] = False
    summary: str | None = None
    eligibility: EligibilityView | None = None


ToolErrorCode = Literal[
    "unknown_tool", "invalid_arguments", "not_found", "timeout", "unavailable", "internal_error"
]


class ToolError(BaseModel):
    code: ToolErrorCode
    message: str


class ToolFailure(BaseModel):
    ok: Literal[False] = False
    error: ToolError
