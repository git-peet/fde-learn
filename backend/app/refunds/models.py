"""The refund request table.

One row per customer refund request. ``approving`` is a durable in-flight state:
a provider failure leaves the row there so the admin can retry with the same id
(the provider idempotency key) instead of issuing a second refund.

A partial unique index allows one active request per order, while rejected
requests stay as history and let the customer ask again.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, text
from sqlmodel import Field, SQLModel

import app.orders.models  # noqa: F401 - registers order for the FK
from app.models import get_datetime_utc

REFUND_STATUS_REQUESTED = "requested"
REFUND_STATUS_APPROVING = "approving"
REFUND_STATUS_APPROVED = "approved"
REFUND_STATUS_REJECTED = "rejected"
# The customer can withdraw a request only while it is still "requested".
REFUND_STATUS_WITHDRAWN = "withdrawn"

REFUND_STATUSES: tuple[str, ...] = (
    REFUND_STATUS_REQUESTED,
    REFUND_STATUS_APPROVING,
    REFUND_STATUS_APPROVED,
    REFUND_STATUS_REJECTED,
    REFUND_STATUS_WITHDRAWN,
)

# How many refund requests one order may ever have, counting withdrawn and
# rejected attempts. Beyond this the remedy is out-of-band support, which this
# build does not implement.
MAX_REFUND_REQUESTS_PER_ORDER = 2


def refund_status_check() -> str:
    """The CHECK expression for ``refund_request.status``, from the tuple."""
    allowed = ", ".join(f"'{status}'" for status in REFUND_STATUSES)
    return f"status IN ({allowed})"


# The request is "open" while it can still be approved.
ACTIVE_REFUND_STATUSES: tuple[str, ...] = (
    REFUND_STATUS_REQUESTED,
    REFUND_STATUS_APPROVING,
)

# The only states a rejected request may restore.
RESTORABLE_ORDER_STATUSES: tuple[str, ...] = ("paid", "shipped", "delivered")

# Closed set of error codes; provider text never reaches the column.
REFUND_ERROR_PROVIDER = "provider_error"
REFUND_ERROR_FAILED = "refund_failed"
REFUND_ERROR_UNKNOWN_PAYMENT = "unknown_payment"


class RefundRequest(SQLModel, table=True):
    """A full-refund request for one order, with its decision trail."""

    __tablename__ = "refund_request"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_id: uuid.UUID = Field(foreign_key="order.id", ondelete="RESTRICT", index=True)
    status: str = Field(default=REFUND_STATUS_REQUESTED, max_length=20, index=True)
    previous_order_status: str = Field(max_length=20)
    amount_cents: int
    reason: str | None = Field(default=None, max_length=500)
    decided_reason: str | None = Field(default=None, max_length=500)
    decided_by_user_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="RESTRICT"
    )
    last_error: str | None = Field(default=None, max_length=32)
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
        CheckConstraint(refund_status_check(), name="ck_refund_request_status"),
        CheckConstraint(
            "previous_order_status IN ('paid', 'shipped', 'delivered')",
            name="ck_refund_request_previous_status",
        ),
        CheckConstraint("amount_cents > 0", name="ck_refund_request_amount_positive"),
        Index(
            "uq_refund_request_active_per_order",
            "order_id",
            unique=True,
            postgresql_where=text("status IN ('requested', 'approving')"),
        ),
        Index("ix_refund_request_created_at", "created_at"),
    )
