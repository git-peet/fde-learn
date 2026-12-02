"""Outbox event table.

One row per published domain event, written in the same transaction as the
business change it describes. There is no consumer in this MVP: the table exists
so a future publisher can deliver events without losing them.

``sequence`` is a bigint identity column meant as an ordering aid for people and
for audits. It is **not** a loss-free consumer cursor:

* a rolled-back insert consumes a value, so gaps occur;
* a row committed later can carry a smaller number than one committed earlier
  under concurrency;
* there is no acknowledgement column.

A future consumer must therefore define its own ordering and acknowledgement
semantics (for example a delivery table or an at-least-once queue) and must not
poll ``WHERE sequence > N`` as if it were loss-free.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Column, DateTime, Identity, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models import get_datetime_utc


class OutboxEvent(SQLModel, table=True):
    """An immutable published event. Rows are never updated or deleted."""

    __tablename__ = "outbox_event"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # Ordering aid only; see the module docstring.
    sequence: int | None = Field(
        default=None,
        sa_column=Column(
            BigInteger, Identity(always=True), nullable=False, unique=True
        ),
    )
    event_type: str = Field(max_length=64)
    entity: str = Field(max_length=32)
    entity_id: uuid.UUID
    payload: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    __table_args__ = (Index("ix_outbox_event_entity", "entity", "entity_id"),)
