"""Database models. Importing this package registers every table on ``Base``."""

from app.models.base import Base
from app.models.document import Document, DocumentChunk
from app.models.order import Order, OrderItem, Shipment
from app.models.ticket import SupportTicket
from app.models.user import User

__all__ = [
    "Base",
    "Document",
    "DocumentChunk",
    "Order",
    "OrderItem",
    "Shipment",
    "SupportTicket",
    "User",
]
