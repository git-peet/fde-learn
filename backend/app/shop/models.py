"""Commerce table models for Phase 2: address, coupon, cart and cart item.

Conventions follow the catalogue models: explicit table names, UUID keys
generated in Python, timezone-aware timestamps, and named constraints so the
database is the authority (SQLModel table models do not enforce ``Field``
bounds themselves).

Deliberate choices:

- One open cart per user is guaranteed by a partial unique index rather than by
  application code, so two concurrent requests cannot create two carts.
- A cart item snapshots nothing: its price comes from the product at read time.
  Checkout in Phase 3 freezes prices on the order.
- ``coupon.used_count`` is only ever changed by the guarded reservation helper
  that checkout calls; applying a coupon to a cart does not reserve it.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, text
from sqlmodel import Field, SQLModel

import app.catalog.models  # noqa: F401 - registers the product table for the cart_item FK
from app.models import get_datetime_utc

MAX_CART_ITEM_QUANTITY = 99
CART_STATUS_OPEN = "open"
CART_STATUS_CHECKED_OUT = "checked_out"
DISCOUNT_PERCENT = "percent"
DISCOUNT_AMOUNT = "amount"


class Address(SQLModel, table=True):
    """A shipping address owned by one user. Billing equals shipping."""

    __tablename__ = "address"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    full_name: str = Field(min_length=1, max_length=200)
    line1: str = Field(min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=120)
    postal_code: str = Field(min_length=1, max_length=20)
    country: str = Field(default="NL", max_length=2)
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
            "char_length(country) = 2 AND country = upper(country)",
            name="ck_address_country_iso",
        ),
    )


class Coupon(SQLModel, table=True):
    """A percent-or-amount discount with a validity window and a use cap."""

    __tablename__ = "coupon"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    code: str = Field(min_length=1, max_length=40, unique=True, index=True)
    discount_type: str = Field(max_length=10)
    percent_off: int | None = Field(default=None)
    amount_off_cents: int | None = Field(default=None)
    valid_from: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
    )
    valid_until: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    max_uses: int | None = Field(default=None)
    used_count: int = Field(default=0)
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
            "discount_type IN ('percent', 'amount')",
            name="ck_coupon_discount_type",
        ),
        CheckConstraint(
            "(percent_off IS NOT NULL AND amount_off_cents IS NULL) "
            "OR (percent_off IS NULL AND amount_off_cents IS NOT NULL)",
            name="ck_coupon_discount_kind",
        ),
        CheckConstraint(
            "percent_off IS NULL OR (percent_off BETWEEN 1 AND 100)",
            name="ck_coupon_percent_range",
        ),
        CheckConstraint(
            "amount_off_cents IS NULL OR amount_off_cents > 0",
            name="ck_coupon_amount_positive",
        ),
        CheckConstraint("used_count >= 0", name="ck_coupon_used_count_non_negative"),
        CheckConstraint(
            "max_uses IS NULL OR max_uses > 0", name="ck_coupon_max_uses_positive"
        ),
    )


class Cart(SQLModel, table=True):
    """One open cart per user, enforced by a partial unique index."""

    __tablename__ = "cart"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    status: str = Field(default=CART_STATUS_OPEN, max_length=16)
    coupon_id: uuid.UUID | None = Field(
        default=None, foreign_key="coupon.id", ondelete="RESTRICT"
    )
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
        CheckConstraint("status IN ('open', 'checked_out')", name="ck_cart_status"),
        Index(
            "ix_cart_open_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )


class CartItem(SQLModel, table=True):
    """One product line in a cart; quantity is bounded by a CHECK."""

    __tablename__ = "cart_item"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    cart_id: uuid.UUID = Field(foreign_key="cart.id", ondelete="CASCADE", index=True)
    product_id: uuid.UUID = Field(
        foreign_key="product.id", ondelete="RESTRICT", index=True
    )
    quantity: int = Field(default=1)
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
        CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_cart_item_quantity"),
        Index("uq_cart_item_cart_product", "cart_id", "product_id", unique=True),
    )
