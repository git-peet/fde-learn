"""Order tables: one order per checkout, with frozen totals and snapshots.

Totals and the shipping address are copied onto the order when it is created,
so later product or address edits cannot change an existing order. Item rows
snapshot the product name and unit price for the same reason.

``order`` is a reserved SQL word; SQLAlchemy quotes it, and raw SQL must quote it
too.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index
from sqlmodel import Field, SQLModel

import app.catalog.models  # noqa: F401 - registers product for the FK
import app.shop.models  # noqa: F401 - registers coupon for the FK
from app.models import get_datetime_utc

# The status values and their transitions live in the pure state module; they
# are re-exported here because the order tables have always published them.
from app.orders.state import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_DELIVERED,
    ORDER_STATUS_PAID,
    ORDER_STATUS_PENDING,
    ORDER_STATUS_REFUND_REQUESTED,
    ORDER_STATUS_REFUNDED,
    ORDER_STATUS_SHIPPED,
    ORDER_STATUSES,
    order_status_check,
)

__all__ = [
    "ORDER_STATUS_CANCELLED",
    "ORDER_STATUS_DELIVERED",
    "ORDER_STATUS_PAID",
    "ORDER_STATUS_PENDING",
    "ORDER_STATUS_REFUND_REQUESTED",
    "ORDER_STATUS_REFUNDED",
    "ORDER_STATUS_SHIPPED",
    "ORDER_STATUSES",
    "Order",
    "OrderItem",
]

STOCK_REASON_ORDER_RESERVED = "order_reserved"
STOCK_REASON_ORDER_CANCELLED = "order_cancelled"


class Order(SQLModel, table=True):
    """A checkout attempt with frozen totals and a shipping snapshot."""

    __tablename__ = "order"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # Deliberately RESTRICT: orders outlive customer accounts.
    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="RESTRICT", index=True)
    status: str = Field(default=ORDER_STATUS_PENDING, max_length=20, index=True)
    subtotal_cents: int
    discount_cents: int = Field(default=0)
    shipping_cents: int = Field(default=0)
    total_cents: int
    coupon_id: uuid.UUID | None = Field(
        default=None, foreign_key="coupon.id", ondelete="RESTRICT"
    )
    shipping_full_name: str = Field(max_length=200)
    shipping_line1: str = Field(max_length=200)
    shipping_line2: str | None = Field(default=None, max_length=200)
    shipping_city: str = Field(max_length=120)
    shipping_postal_code: str = Field(max_length=20)
    shipping_country: str = Field(max_length=2)
    idempotency_key: str = Field(max_length=64)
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
        CheckConstraint(order_status_check(), name="ck_order_status"),
        CheckConstraint(
            "subtotal_cents >= 0 AND discount_cents >= 0 AND shipping_cents >= 0",
            name="ck_order_amounts_non_negative",
        ),
        CheckConstraint(
            "discount_cents <= subtotal_cents",
            name="ck_order_discount_within_subtotal",
        ),
        CheckConstraint(
            "total_cents = subtotal_cents - discount_cents + shipping_cents",
            name="ck_order_total_matches_parts",
        ),
        Index(
            "uq_order_user_idempotency_key",
            "user_id",
            "idempotency_key",
            unique=True,
        ),
    )


class OrderItem(SQLModel, table=True):
    """One frozen product line of an order."""

    __tablename__ = "order_item"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_id: uuid.UUID = Field(foreign_key="order.id", ondelete="CASCADE", index=True)
    product_id: uuid.UUID = Field(
        foreign_key="product.id", ondelete="RESTRICT", index=True
    )
    name: str = Field(max_length=200)
    unit_price_cents: int
    quantity: int
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_order_item_quantity"),
        CheckConstraint(
            "unit_price_cents >= 0",
            name="ck_order_item_unit_price_non_negative",
        ),
        Index("uq_order_item_order_product", "order_id", "product_id", unique=True),
    )
