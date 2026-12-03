"""The review table.

A review is anchored to the order item that earned it, so "purchase verified"
is a database fact: ``order_item_id`` is unique, which is what actually prevents
a second review for the same purchase. Hidden reviews stay in the table with a
reason, so moderation never destroys the customer's record.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, Index, Text
from sqlmodel import Field, SQLModel

import app.orders.models  # noqa: F401 - registers order_item for the FK
from app.models import get_datetime_utc

MIN_RATING = 1
MAX_RATING = 5
MAX_BODY_LENGTH = 2000
MAX_MODERATION_REASON = 500


class Review(SQLModel, table=True):
    """One review per delivered order item."""

    __tablename__ = "review"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_item_id: uuid.UUID = Field(
        foreign_key="order_item.id", ondelete="RESTRICT", index=True
    )
    product_id: uuid.UUID = Field(
        foreign_key="product.id", ondelete="RESTRICT", index=True
    )
    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="RESTRICT", index=True)
    rating: int
    body: str = Field(sa_column=Column(Text, nullable=False))
    hidden_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True), nullable=True
    )
    hidden_by_user_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="RESTRICT"
    )
    hidden_reason: str | None = Field(default=None, max_length=MAX_MODERATION_REASON)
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
            f"rating BETWEEN {MIN_RATING} AND {MAX_RATING}",
            name="ck_review_rating_range",
        ),
        CheckConstraint(
            "char_length(body) BETWEEN 1 AND 2000", name="ck_review_body_length"
        ),
        CheckConstraint(
            "hidden_at IS NULL OR hidden_reason IS NOT NULL",
            name="ck_review_hidden_reason_required",
        ),
        Index("uq_review_order_item_id", "order_item_id", unique=True),
        Index("ix_review_product_visible", "product_id", "hidden_at"),
    )
