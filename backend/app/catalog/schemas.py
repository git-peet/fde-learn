"""Catalogue schemas: public responses and admin write payloads.

Public response models expose only what the storefront may see. Admin write
models are non-table classes on purpose: SQLModel only enforces ``ge``,
``min_length``, ``max_length`` and ``pattern`` for classes that are not tables,
and they are the API-boundary validation this catalogue relies on.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints, field_validator
from sqlmodel import Field, SQLModel


class CategoryPublic(SQLModel):
    """A category as exposed by the public catalogue."""

    id: uuid.UUID
    name: str
    slug: str
    parent_id: uuid.UUID | None = None


class CategoriesPublic(SQLModel):
    data: list[CategoryPublic]
    count: int


class ProductPublic(SQLModel):
    """An active product as exposed by the public catalogue."""

    id: uuid.UUID
    name: str
    slug: str
    description: str
    price_cents: int
    currency: str
    stock_qty: int
    image_url: str | None = None
    category_id: uuid.UUID
    created_at: datetime


class ProductDetailPublic(ProductPublic):
    """The product page view: the shared fields plus the review aggregate.

    The list keeps plain ``ProductPublic`` on purpose: the aggregate is computed
    for one product at a time, and a shared model would either 500 the list or
    silently report zero reviews there.
    """

    rating_average: float | None = None
    review_count: int = 0


class ProductsPublic(SQLModel):
    data: list[ProductPublic]
    count: int


SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"

# SQLModel's Field() has no ``pattern`` argument, so string shape validation is
# expressed with pydantic constraints on the annotation instead.
CategorySlug = Annotated[
    str,
    StringConstraints(min_length=1, max_length=120, pattern=SLUG_PATTERN),
]
ProductSlug = Annotated[
    str,
    StringConstraints(min_length=1, max_length=200, pattern=SLUG_PATTERN),
]
EuroAmount = Annotated[
    str, StringConstraints(min_length=3, max_length=3, pattern=r"^EUR$")
]


class CategoryCreate(SQLModel):
    """Admin payload for creating a category."""

    name: str = Field(min_length=1, max_length=120)
    slug: CategorySlug
    parent_id: uuid.UUID | None = None


class CategoryUpdate(SQLModel):
    """Admin payload for updating a category; every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: CategorySlug | None = None
    parent_id: uuid.UUID | None = None


class CategoryAdmin(SQLModel):
    """Category as returned to a superuser, including bookkeeping fields."""

    id: uuid.UUID
    name: str
    slug: str
    parent_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ProductCreate(SQLModel):
    """Admin payload for creating a product."""

    name: str = Field(min_length=1, max_length=200)
    slug: ProductSlug
    description: str = Field(min_length=1)
    price_cents: int = Field(ge=0)
    currency: EuroAmount = "EUR"
    stock_qty: int = Field(default=0, ge=0)
    is_active: bool = True
    image_url: str | None = Field(default=None, max_length=500)
    category_id: uuid.UUID


class ProductUpdate(SQLModel):
    """Admin payload for updating a product; every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    slug: ProductSlug | None = None
    description: str | None = Field(default=None, min_length=1)
    price_cents: int | None = Field(default=None, ge=0)
    currency: EuroAmount | None = None
    stock_qty: int | None = Field(default=None, ge=0)
    is_active: bool | None = None
    image_url: str | None = Field(default=None, max_length=500)
    category_id: uuid.UUID | None = None


class ProductAdmin(SQLModel):
    """Product as returned to a superuser, including bookkeeping fields."""

    id: uuid.UUID
    name: str
    slug: str
    description: str
    price_cents: int
    currency: str
    stock_qty: int
    is_active: bool
    image_url: str | None = None
    category_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class StockReason(StrEnum):
    """Why stock changed. Later phases add members for order and refund flows."""

    MANUAL_ADJUSTMENT = "manual_adjustment"


class StockAdjustmentCreate(SQLModel):
    """Admin payload for a stock adjustment.

    The delta may be negative; zero is rejected because a movement that changes
    nothing would only clutter the ledger.
    """

    delta: int = Field(ge=-1_000_000, le=1_000_000)
    reason: StockReason = StockReason.MANUAL_ADJUSTMENT

    @field_validator("delta")
    @classmethod
    def _reject_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("delta must not be zero")
        return value


class StockMovementAdmin(SQLModel):
    """A ledger row as returned to a superuser. There is no updated_at."""

    id: uuid.UUID
    product_id: uuid.UUID
    delta: int
    reason: str
    order_id: uuid.UUID | None = None
    created_at: datetime


class StockAdjustmentResult(SQLModel):
    """Result of one stock adjustment: the new quantity and the ledger row."""

    product_id: uuid.UUID
    stock_qty: int
    movement: StockMovementAdmin


class ProductsAdmin(SQLModel):
    """Paginated admin product listing (active and inactive)."""

    data: list[ProductAdmin]
    count: int
