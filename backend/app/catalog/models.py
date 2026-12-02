"""Catalogue table models: Category, Product and StockMovement.

These models live in their own module so the template's ``User``/``Item``
example in ``app.models`` stays untouched. Alembic only sees tables that are
already in ``SQLModel.metadata`` when ``env.py`` reads it, so this module is
imported there.

Money is stored as integer cents plus a currency code, never as a float.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Text
from sqlmodel import Field, Relationship, SQLModel

from app.models import get_datetime_utc


class CategoryBase(SQLModel):
    """Fields shared by every category representation."""

    name: str = Field(min_length=1, max_length=120, index=True)
    slug: str = Field(min_length=1, max_length=120, unique=True, index=True)
    # One nesting level only; the rule itself is enforced by the admin layer.
    parent_id: uuid.UUID | None = Field(
        default=None,
        foreign_key="category.id",
        ondelete="RESTRICT",
        index=True,
    )


class Category(CategoryBase, table=True):
    """Catalogue category."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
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
    products: list[Product] = Relationship(back_populates="category")


class ProductBase(SQLModel):
    """Fields shared by every product representation."""

    name: str = Field(min_length=1, max_length=200, index=True)
    slug: str = Field(min_length=1, max_length=200, unique=True, index=True)
    description: str = Field(sa_type=Text)
    price_cents: int = Field(ge=0)
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    stock_qty: int = Field(ge=0)
    is_active: bool = Field(default=True)
    image_url: str | None = Field(default=None, max_length=500)
    category_id: uuid.UUID = Field(
        foreign_key="category.id",
        ondelete="RESTRICT",
        index=True,
    )


class Product(ProductBase, table=True):
    """Catalogue product. Prices and stock are validated by the database too."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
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
    category: Category | None = Relationship(back_populates="products")

    __table_args__ = (
        CheckConstraint(
            "price_cents >= 0",
            name="ck_product_price_cents_non_negative",
        ),
        CheckConstraint(
            "stock_qty >= 0",
            name="ck_product_stock_qty_non_negative",
        ),
        CheckConstraint("currency = 'EUR'", name="ck_product_currency_eur"),
    )


class StockMovement(SQLModel, table=True):
    """Append-only stock ledger row.

    A movement is never updated or deleted: there is no ``updated_at`` column
    and nothing exposes a mutation route. ``product_id`` is ``ON DELETE
    RESTRICT`` so a product that has history cannot be hard-deleted.
    """

    __tablename__ = "stock_movement"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    product_id: uuid.UUID = Field(
        foreign_key="product.id", ondelete="RESTRICT", index=True
    )
    delta: int
    reason: str = Field(max_length=32)
    # No foreign key yet: there is no Order table until Phase 2/3.
    order_id: uuid.UUID | None = Field(default=None)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        CheckConstraint(
            "delta <> 0",
            name="ck_stock_movement_delta_non_zero",
        ),
    )
