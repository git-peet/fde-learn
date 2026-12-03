"""Read-only views of the audit trail for administrators."""

import uuid
from datetime import datetime
from typing import Any

from sqlmodel import Field, SQLModel


class AuditLogPublic(SQLModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    action: str
    entity: str
    entity_id: uuid.UUID
    data: dict[str, Any] | None = Field(default=None)
    created_at: datetime
