"""Request/response schemas for refund requests."""

import uuid
from datetime import datetime

from sqlmodel import Field, SQLModel


class RefundRequestCreate(SQLModel):
    """The customer's optional note; the amount is always the full payment."""

    reason: str | None = Field(default=None, max_length=500)


class RefundDecision(SQLModel):
    """An admin rejection reason: required, bounded, stored and audited."""

    reason: str = Field(min_length=1, max_length=500)


class RefundRequestPublic(SQLModel):
    id: uuid.UUID
    order_id: uuid.UUID
    status: str
    previous_order_status: str
    amount_cents: int
    reason: str | None = None
    decided_reason: str | None = None
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime
