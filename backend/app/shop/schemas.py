"""Address and cart request/response schemas for Phase 2."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import StringConstraints, field_validator
from sqlmodel import Field, SQLModel

CountryCode = Annotated[
    str, StringConstraints(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
]
CouponCode = Annotated[
    str, StringConstraints(min_length=1, max_length=40, strip_whitespace=True)
]

MAX_QUANTITY = 99
MIN_QUANTITY = 1


class AddressCreate(SQLModel):
    """Payload for creating an address."""

    full_name: str = Field(min_length=1, max_length=200)
    line1: str = Field(min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=120)
    postal_code: str = Field(min_length=1, max_length=20)
    country: CountryCode = "NL"

    @field_validator("country", mode="before")
    @classmethod
    def _uppercase_country(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class AddressUpdate(SQLModel):
    """Payload for updating an address; every field is optional."""

    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    line1: str | None = Field(default=None, min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, min_length=1, max_length=120)
    postal_code: str | None = Field(default=None, min_length=1, max_length=20)
    country: CountryCode | None = None

    @field_validator("country", mode="before")
    @classmethod
    def _uppercase_country(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class AddressPublic(SQLModel):
    """An address as returned to its owner."""

    id: uuid.UUID
    full_name: str
    line1: str
    line2: str | None = None
    city: str
    postal_code: str
    country: str
    created_at: datetime
    updated_at: datetime


class AddressesPublic(SQLModel):
    data: list[AddressPublic]
    count: int


class CouponApply(SQLModel):
    """Payload for applying a coupon code to the cart."""

    code: CouponCode

    @field_validator("code")
    @classmethod
    def _normalise(cls, value: str) -> str:
        return value.strip().upper()


class CouponPublic(SQLModel):
    """A coupon as shown inside a cart. Usage counters stay internal."""

    code: str
    discount_type: str
    percent_off: int | None = None
    amount_off_cents: int | None = None
    valid_until: datetime | None = None


class CartItemCreate(SQLModel):
    product_id: uuid.UUID
    quantity: int = Field(default=1, ge=MIN_QUANTITY, le=MAX_QUANTITY)


class CartItemUpdate(SQLModel):
    quantity: int = Field(ge=MIN_QUANTITY, le=MAX_QUANTITY)


class CartItemPublic(SQLModel):
    """A cart line with the current product price (not a price snapshot)."""

    id: uuid.UUID
    product_id: uuid.UUID
    name: str
    slug: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int
    stock_qty: int
    is_active: bool


class CartPublic(SQLModel):
    """The open cart. ``id`` is null when the user has no cart yet."""

    id: uuid.UUID | None = None
    status: str
    items: list[CartItemPublic]
    item_count: int
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    coupon: CouponPublic | None = None
