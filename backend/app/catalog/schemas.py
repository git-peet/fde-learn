"""Public catalogue response schemas.

Only fields the storefront may see are exposed here. Table models keep their
own concern (persistence); these schemas are the public contract and, being
non-table SQLModel classes, they do enforce their field constraints.
"""

import uuid
from datetime import datetime

from sqlmodel import SQLModel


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


class ProductsPublic(SQLModel):
    data: list[ProductPublic]
    count: int
