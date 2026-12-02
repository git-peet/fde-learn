"""Payment tables: payment intents and processed webhook events.

``payment.order_id`` references the order created by checkout (P3.2); the
constraint was deferred in P3.1 until the order table existed.
``processed_webhook_event`` is append-only: its composite unique key makes a
replayed webhook detectable.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index
from sqlmodel import Field, SQLModel

import app.orders.models  # noqa: F401 - registers order for the FK
from app.models import get_datetime_utc


class Payment(SQLModel, table=True):
    """One payment attempt per order, with a unique provider reference."""

    __tablename__ = "payment"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_id: uuid.UUID = Field(foreign_key="order.id", ondelete="RESTRICT")
    provider: str = Field(max_length=32)
    provider_reference: str = Field(max_length=200, unique=True, index=True)
    status: str = Field(max_length=20, index=True)
    amount_cents: int
    currency: str = Field(default="EUR", max_length=3)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed', 'refunded')",
            name="ck_payment_status",
        ),
        CheckConstraint("amount_cents > 0", name="ck_payment_amount_positive"),
        CheckConstraint("currency = 'EUR'", name="ck_payment_currency_eur"),
        Index("uq_payment_order_id", "order_id", unique=True),
    )


class ProcessedWebhookEvent(SQLModel, table=True):
    """Append-only marker of a provider event that has been handled."""

    __tablename__ = "processed_webhook_event"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    provider: str = Field(max_length=32)
    provider_event_id: str = Field(max_length=200)
    received_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "uq_processed_webhook_event_provider_event",
            "provider",
            "provider_event_id",
            unique=True,
        ),
    )
