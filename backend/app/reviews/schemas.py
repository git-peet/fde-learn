"""Request and response shapes for reviews."""

import uuid
from datetime import datetime

from pydantic import field_validator
from sqlmodel import Field, SQLModel

from app.reviews.models import (
    MAX_BODY_LENGTH,
    MAX_MODERATION_REASON,
    MAX_RATING,
    MIN_RATING,
)


def _strip_required(value: str) -> str:
    """A value that is only whitespace is not a value."""
    stripped = value.strip()
    if stripped == "":
        raise ValueError("must not be blank")
    return stripped


class ReviewCreate(SQLModel):
    order_item_id: uuid.UUID
    rating: int = Field(ge=MIN_RATING, le=MAX_RATING)
    body: str = Field(min_length=1, max_length=MAX_BODY_LENGTH)

    _strip_body = field_validator("body")(_strip_required)


class ReviewUpdate(SQLModel):
    rating: int | None = Field(default=None, ge=MIN_RATING, le=MAX_RATING)
    body: str | None = Field(default=None, min_length=1, max_length=MAX_BODY_LENGTH)

    @field_validator("body")
    @classmethod
    def _strip_body(cls, value: str | None) -> str | None:
        return None if value is None else _strip_required(value)


class ReviewModeration(SQLModel):
    reason: str = Field(min_length=1, max_length=MAX_MODERATION_REASON)

    _strip_reason = field_validator("reason")(_strip_required)


DEMO_BODY_PREFIX = "[demo]"


class ReviewPublic(SQLModel):
    id: uuid.UUID
    order_item_id: uuid.UUID
    product_id: uuid.UUID
    rating: int
    body: str
    author_name: str
    hidden_at: datetime | None = None
    # A simulated review from the opt-in demo seed; labelled wherever it shows.
    demo: bool = False
    created_at: datetime
    updated_at: datetime


class ReviewsPublic(SQLModel):
    data: list[ReviewPublic]
    count: int
    rating_average: float | None = None
