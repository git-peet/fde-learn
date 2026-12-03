"""Read-only views of published outbox events for administrators."""

import uuid
from datetime import datetime
from typing import Any

from sqlmodel import Field, SQLModel


class OutboxEventPublic(SQLModel):
    id: uuid.UUID
    sequence: int | None = None
    event_type: str
    entity: str
    entity_id: uuid.UUID
    payload: dict[str, Any] | None = Field(default=None)
    created_at: datetime
