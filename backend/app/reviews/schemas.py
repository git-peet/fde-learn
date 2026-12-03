"""Request and response shapes for reviews."""

import uuid
from datetime import datetime

from sqlmodel import Field, SQLModel

from app.reviews.models import (
    MAX_BODY_LENGTH,
    MAX_MODERATION_REASON,
    MAX_RATING,
    MIN_RATING,
)


class ReviewCreate(SQLModel):
    order_item_id: uuid.UUID
    rating: int = Field(ge=MIN_RATING, le=MAX_RATING)
    body: str = Field(min_length=1, max_length=MAX_BODY_LENGTH)


class ReviewUpdate(SQLModel):
    rating: int | None = Field(default=None, ge=MIN_RATING, le=MAX_RATING)
    body: str | None = Field(default=None, min_length=1, max_length=MAX_BODY_LENGTH)


class ReviewModeration(SQLModel):
    reason: str = Field(min_length=1, max_length=MAX_MODERATION_REASON)


class ReviewPublic(SQLModel):
    id: uuid.UUID
    order_item_id: uuid.UUID
    product_id: uuid.UUID
    rating: int
    body: str
    author_name: str
    hidden_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ReviewsPublic(SQLModel):
    data: list[ReviewPublic]
    count: int
    rating_average: float | None = None
