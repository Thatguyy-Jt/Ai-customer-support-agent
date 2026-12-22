"""The signed-in customer."""

from pydantic import BaseModel


class MeResponse(BaseModel):
    name: str
    role: str
    trace_id: str
