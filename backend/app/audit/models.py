"""Audit trail table.

Introduced in P3.3 because a late payment refunded after its order was already
cancelled needs a permanent record, and no existing table can hold one. P4.2
extends this module (transactional audit for every transition, plus outbox
events) rather than creating the table again.

Append-only: rows have a creation time and are never updated or deleted.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Column, DateTime, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models import get_datetime_utc


class AuditLog(SQLModel, table=True):
    """One recorded action. ``actor_user_id`` is null for system actions."""

    __tablename__ = "audit_log"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    actor_user_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="RESTRICT"
    )
    action: str = Field(max_length=64)
    entity: str = Field(max_length=32)
    entity_id: uuid.UUID
    data: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    __table_args__ = (Index("ix_audit_log_entity", "entity", "entity_id"),)
