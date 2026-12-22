"""The page's hand-written types must match what the API returns."""

import re
from pathlib import Path

import pytest

from app.config import Settings
from app.main import create_app

TYPES = Path(__file__).resolve().parents[3] / "frontend" / "lib" / "types.ts"
INTERFACE = re.compile(r"export interface (\w+) \{(.*?)\n\}", re.DOTALL)
FIELD = re.compile(r"^  (\w+):", re.MULTILINE)
SCHEMAS = {
    "Me": "MeResponse",
    "ConversationSummary": "ConversationSummaryView",
    "ConversationList": "ConversationListResponse",
    "Conversation": "ConversationResponse",
    "Message": "MessageView",
    "PendingAction": "PendingActionView",
    "ChatReply": "ChatResponse",
    "ConfirmResult": "ConfirmResponse",
    "CancelResult": "CancelResponse",
    "ErrorBody": "ErrorResponse",
}


@pytest.mark.parametrize(("interface", "schema"), SCHEMAS.items())
def test_fields_match(offline_settings: Settings, interface: str, schema: str) -> None:
    interfaces = dict(INTERFACE.findall(TYPES.read_text(encoding="utf-8")))
    api = create_app(offline_settings).openapi()["components"]["schemas"]
    assert set(FIELD.findall(interfaces[interface])) == set(api[schema]["properties"])
