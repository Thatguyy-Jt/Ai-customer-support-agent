"""Fictional demo records. The same date always produces the same records."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, NamedTuple
from uuid import UUID, uuid5

from app.models import (
    Base,
    Document,
    DocumentChunk,
    Order,
    OrderItem,
    Shipment,
    SupportTicket,
    User,
)

Row = dict[str, Any]

POLICIES = Path(__file__).parent / "policies"
# Changing this would give every seeded row a new ID.
NAMESPACE = UUID("6f0e3f0c-3a52-4d0e-9a55-0d6a4b1c2e77")

AMARA = "amara.cole@example.com"
DANIEL = "daniel.reyes@example.com"
SAM = "sam.okoro@example.com"


class ItemSpec(NamedTuple):
    sku: str
    name: str
    category: str
    unit_price: str
    item_status: str
    quantity: int = 1


class ShipmentSpec(NamedTuple):
    carrier: str
    tracking_ref: str
    status: str
    # Days from the seed date. Negative means in the past.
    due_in_days: int


class OrderSpec(NamedTuple):
    reference: str
    customer: str
    status: str
    placed_days_ago: int
    items: tuple[ItemSpec, ...]
    shipment: ShipmentSpec | None = None


class PolicySpec(NamedTuple):
    title: str
    version: int
    category: str
    effective_from: date
    active: bool
    filename: str


USERS = (
    (AMARA, "Amara Cole", "customer"),
    (DANIEL, "Daniel Reyes", "customer"),
    (SAM, "Sam Okoro", "operator"),
)

ORDERS = (
    OrderSpec(
        "ORD-2048",
        AMARA,
        "in_transit",
        2,
        (
            ItemSpec("HOM-110", "Ceramic Planter", "home", "24.00", "shipped", 2),
            ItemSpec("APP-204", "Wool Scarf", "apparel", "32.50", "shipped"),
        ),
        ShipmentSpec("Northwind Parcel", "NWP-700248", "in_transit", 3),
    ),
    OrderSpec(
        "ORD-2052",
        AMARA,
        "processing",
        1,
        (ItemSpec("ELE-330", "Desk Charger", "electronics", "39.99", "pending"),),
    ),
    OrderSpec(
        "ORD-2031",
        AMARA,
        "delivered",
        14,
        (
            ItemSpec("ELE-301", "Wireless Headphones", "electronics", "89.99", "delivered"),
            ItemSpec("APP-215", "Rain Jacket", "apparel", "74.00", "delivered"),
        ),
        ShipmentSpec("Northwind Parcel", "NWP-700231", "delivered", -10),
    ),
    OrderSpec(
        "ORD-1987",
        AMARA,
        "delivered",
        50,
        (ItemSpec("HOM-122", "Reading Lamp", "home", "45.00", "delivered"),),
        ShipmentSpec("Bluebird Couriers", "BBC-519870", "delivered", -45),
    ),
    OrderSpec(
        "ORD-2049",
        DANIEL,
        "in_transit",
        8,
        (ItemSpec("HOM-140", "Coffee Grinder", "home", "58.00", "shipped"),),
        ShipmentSpec("Bluebird Couriers", "BBC-520490", "delayed", 5),
    ),
    OrderSpec(
        "ORD-2040",
        DANIEL,
        "delivered",
        25,
        (
            ItemSpec("ELE-318", "Portable Speaker", "electronics", "64.99", "delivered"),
            ItemSpec("APP-221", "Cotton Sweater", "apparel", "49.00", "delivered"),
        ),
        ShipmentSpec("Northwind Parcel", "NWP-700240", "delivered", -20),
    ),
    OrderSpec(
        "ORD-2035",
        DANIEL,
        "delivered",
        16,
        (
            ItemSpec("GFT-050", "Gift Card", "gift_card", "50.00", "delivered"),
            ItemSpec("PER-401", "Skincare Set", "personal_care", "36.00", "delivered"),
            ItemSpec("HOM-105", "Stoneware Mug", "home", "14.50", "returned"),
        ),
        ShipmentSpec("Bluebird Couriers", "BBC-520350", "delivered", -12),
    ),
    OrderSpec(
        "ORD-2010",
        DANIEL,
        "cancelled",
        30,
        (ItemSpec("APP-230", "Canvas Backpack", "apparel", "68.00", "cancelled"),),
    ),
)

POLICY_DOCUMENTS = (
    PolicySpec("Returns Policy", 1, "returns", date(2025, 1, 1), False, "returns-v1.md"),
    PolicySpec("Returns Policy", 2, "returns", date(2026, 1, 1), True, "returns-v2.md"),
    PolicySpec("Shipping Policy", 1, "shipping", date(2026, 1, 1), True, "shipping-v1.md"),
    PolicySpec("Store FAQ", 1, "faq", date(2026, 1, 1), True, "faq-v1.md"),
)


def seed_id(kind: str, key: str) -> UUID:
    return uuid5(NAMESPACE, f"{kind}:{key}")


def split_sections(markdown: str) -> list[tuple[str, str]]:
    """Split policy text into (heading, text) pairs, one per ``##`` heading."""
    before, *parts = f"\n{markdown}".split("\n## ")
    if before.strip():
        raise ValueError("policy text must start with a ## heading")
    if not parts:
        raise ValueError("policy text has no ## headings")
    sections = []
    for part in parts:
        heading, _, body = part.partition("\n")
        if not heading.strip() or not body.strip():
            raise ValueError("every policy section needs a heading and text")
        sections.append((heading.strip(), body.strip()))
    return sections


def build_records(as_of: date) -> list[tuple[type[Base], list[Row]]]:
    """Return the rows for each table, ordered so that parents come first."""
    noon = datetime.combine(as_of, time(12), UTC)

    users: list[Row] = [
        # clerk_user_id is left out so that seeding never overwrites a link.
        {
            "id": seed_id("user", email),
            "email": email,
            "name": name,
            "role": role,
            "created_at": noon - timedelta(days=90),
        }
        for email, name, role in USERS
    ]

    orders: list[Row] = []
    items: list[Row] = []
    shipments: list[Row] = []
    for order in ORDERS:
        order_id = seed_id("order", order.reference)
        orders.append(
            {
                "id": order_id,
                "user_id": seed_id("user", order.customer),
                "reference": order.reference,
                "status": order.status,
                "placed_at": noon - timedelta(days=order.placed_days_ago),
                "total": sum(
                    (Decimal(item.unit_price) * item.quantity for item in order.items), Decimal(0)
                ),
                "currency": "USD",
            }
        )
        items.extend(
            {
                "id": seed_id("item", f"{order.reference}:{item.sku}"),
                "order_id": order_id,
                "sku": item.sku,
                "name": item.name,
                "category": item.category,
                "quantity": item.quantity,
                "unit_price": Decimal(item.unit_price),
                "item_status": item.item_status,
            }
            for item in order.items
        )
        if order.shipment:
            due = noon + timedelta(days=order.shipment.due_in_days)
            shipments.append(
                {
                    "id": seed_id("shipment", order.reference),
                    "order_id": order_id,
                    "carrier": order.shipment.carrier,
                    "tracking_ref": order.shipment.tracking_ref,
                    "status": order.shipment.status,
                    "estimated_delivery": due.date(),
                    "delivered_at": due if order.shipment.status == "delivered" else None,
                }
            )

    documents: list[Row] = []
    chunks: list[Row] = []
    # Inactive versions go first, because only one version may be active at a time.
    for policy in sorted(POLICY_DOCUMENTS, key=lambda policy: policy.active):
        key = f"{policy.title}:{policy.version}"
        document_id = seed_id("document", key)
        documents.append(
            {
                "id": document_id,
                "title": policy.title,
                "version": policy.version,
                "category": policy.category,
                "effective_from": policy.effective_from,
                "active": policy.active,
            }
        )
        sections = split_sections((POLICIES / policy.filename).read_text(encoding="utf-8"))
        chunks.extend(
            {
                "id": seed_id("chunk", f"{key}:{position}"),
                "document_id": document_id,
                "position": position,
                "section": section,
                "chunk_text": body,
            }
            for position, (section, body) in enumerate(sections, start=1)
        )

    tickets: list[Row] = [
        {
            "id": seed_id("ticket", "TCK-1001"),
            "user_id": seed_id("user", AMARA),
            "reference": "TCK-1001",
            "topic": "Delivery address",
            "description": "Customer asks whether the delivery address on ORD-2052 can be changed.",
            "priority": "normal",
            "status": "open",
            "created_at": noon - timedelta(days=1),
        },
        {
            "id": seed_id("ticket", "TCK-1002"),
            "user_id": seed_id("user", DANIEL),
            "reference": "TCK-1002",
            "topic": "Damaged item",
            "description": "Customer reports that the speaker in ORD-2040 arrived damaged.",
            "priority": "high",
            "status": "in_progress",
            "created_at": noon - timedelta(days=19),
        },
    ]

    return [
        (User, users),
        (Order, orders),
        (OrderItem, items),
        (Shipment, shipments),
        (Document, documents),
        (DocumentChunk, chunks),
        (SupportTicket, tickets),
    ]
