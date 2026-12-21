"""Inputs and results of the agent's tools."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _clean_reference(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


def _clean_text(value: object) -> object:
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
    query: Annotated[str, BeforeValidator(_clean_text)] = Field(
        min_length=1,
        max_length=300,
        description="What the customer wants to know, in a few words. At most 300 characters.",
    )
    category: Literal["returns", "shipping", "faq"] | None = Field(
        default=None, description="Limit the search to one kind of document."
    )


class OrderItemView(BaseModel):
    id: UUID
    name: str
    category: str
    quantity: int
    status: str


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


class ToolSuccess(BaseModel):
    ok: Literal[True] = True
    source: str
    as_of: datetime


class OrderResult(ToolSuccess):
    source: Literal["order_service"] = "order_service"
    order: OrderView


class TicketResult(ToolSuccess):
    source: Literal["ticket_service"] = "ticket_service"
    ticket: TicketView


class PolicySearchResult(ToolSuccess):
    source: Literal["policy_documents"] = "policy_documents"
    passages: list[PassageView]


ToolErrorCode = Literal[
    "unknown_tool", "invalid_arguments", "not_found", "timeout", "unavailable", "internal_error"
]


class ToolError(BaseModel):
    code: ToolErrorCode
    message: str


class ToolFailure(BaseModel):
    ok: Literal[False] = False
    error: ToolError
