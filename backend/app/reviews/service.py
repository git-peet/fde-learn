"""Review lifecycle: create, edit, list, aggregate, and moderation.

Visibility is a single rule: ``hidden_at IS NULL``. Public lists and the rating
aggregate both read through it, so hiding a review removes it everywhere at once
while the row survives.
"""

import uuid
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.audit.service import record_audit
from app.models import User, get_datetime_utc
from app.orders.models import ORDER_STATUS_DELIVERED, Order, OrderItem
from app.orders.state import CheckoutConflict
from app.reviews.models import Review
from app.reviews.schemas import DEMO_BODY_PREFIX, ReviewPublic

AUDIT_ACTION_REVIEW_HIDDEN = "review_hidden"
AUDIT_ACTION_REVIEW_UNHIDDEN = "review_unhidden"

REVIEW_UNIQUE_CONSTRAINT = "uq_review_order_item_id"


class ReviewNotFound(Exception):
    """The review or the order item does not exist (or is not the caller's)."""


def author_name(full_name: str) -> str:
    """First token only: public pages should not carry the whole profile name."""
    parts = full_name.strip().split()
    return parts[0] if parts else "Customer"


def review_payload(session: Session, review: Review) -> ReviewPublic:
    user = session.get(User, review.user_id)
    return ReviewPublic(
        id=review.id,
        order_item_id=review.order_item_id,
        product_id=review.product_id,
        rating=review.rating,
        body=review.body,
        author_name=author_name(
            user.full_name if user is not None and user.full_name else ""
        ),
        hidden_at=review.hidden_at,
        demo=review.body.startswith(DEMO_BODY_PREFIX),
        created_at=review.created_at,
        updated_at=review.updated_at,
    )


def _reviewed_item(
    session: Session, *, user_id: uuid.UUID, order_item_id: uuid.UUID
) -> OrderItem:
    item = session.get(OrderItem, order_item_id)
    if item is None:
        raise ReviewNotFound("Order item not found")
    order = session.get(Order, item.order_id)
    if order is None or order.user_id != user_id:
        raise ReviewNotFound("Order item not found")
    return item


def create_review(
    session: Session,
    *,
    user_id: uuid.UUID,
    order_item_id: uuid.UUID,
    rating: int,
    body: str,
    now: datetime | None = None,
) -> Review:
    """Record a review for a delivered purchase the caller made."""
    item = _reviewed_item(session, user_id=user_id, order_item_id=order_item_id)
    order = session.get(Order, item.order_id)
    assert order is not None  # _reviewed_item proved it
    if order.status != ORDER_STATUS_DELIVERED:
        raise CheckoutConflict(
            "You can review this item once the order has been delivered"
        )

    review = Review(
        order_item_id=item.id,
        product_id=item.product_id,
        user_id=user_id,
        rating=rating,
        body=body.strip(),
    )
    _ = now  # the row timestamps itself; kept for symmetry with the other services
    session.add(review)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        # Only the one-review-per-item index means "already reviewed"; any other
        # integrity failure is a real error and must not be reported as one.
        if REVIEW_UNIQUE_CONSTRAINT in str(exc.orig):
            raise CheckoutConflict("You have already reviewed this item") from exc
        raise
    session.refresh(review)
    return review


def edit_review(
    session: Session,
    *,
    user_id: uuid.UUID,
    review_id: uuid.UUID,
    rating: int | None,
    body: str | None,
    now: datetime | None = None,
) -> Review:
    """Edit the caller's own review; a hidden review stays hidden."""
    review = session.get(Review, review_id)
    if review is None or review.user_id != user_id:
        raise ReviewNotFound("Review not found")

    if rating is not None:
        review.rating = rating
    if body is not None:
        review.body = body.strip()
    review.updated_at = now or get_datetime_utc()
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


def list_my_reviews(
    session: Session, *, user_id: uuid.UUID, skip: int = 0, limit: int = 20
) -> list[ReviewPublic]:
    rows = session.exec(
        select(Review)
        .where(col(Review.user_id) == user_id)
        .order_by(col(Review.created_at).desc(), col(Review.id).desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return [review_payload(session, review) for review in rows]


def visible_reviews(
    session: Session, *, product_id: uuid.UUID, skip: int, limit: int
) -> list[ReviewPublic]:
    rows = session.exec(
        select(Review)
        .where(col(Review.product_id) == product_id, col(Review.hidden_at).is_(None))
        .order_by(col(Review.created_at).desc(), col(Review.id).desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return [review_payload(session, review) for review in rows]


def rating_summary(
    session: Session, *, product_id: uuid.UUID
) -> tuple[float | None, int]:
    """Average rating and count over visible reviews only."""
    average, count = session.exec(
        select(func.avg(Review.rating), func.count())
        .select_from(Review)
        .where(col(Review.product_id) == product_id, col(Review.hidden_at).is_(None))
    ).one()
    return (round(float(average), 2) if average is not None else None, int(count))


def hide_review(
    session: Session,
    *,
    review_id: uuid.UUID,
    moderator_id: uuid.UUID,
    reason: str,
    now: datetime | None = None,
) -> Review:
    review = session.get(Review, review_id)
    if review is None:
        raise ReviewNotFound("Review not found")

    timestamp = now or get_datetime_utc()
    review.hidden_at = timestamp
    review.hidden_by_user_id = moderator_id
    review.hidden_reason = reason.strip()
    review.updated_at = timestamp
    session.add(review)
    record_audit(
        session,
        action=AUDIT_ACTION_REVIEW_HIDDEN,
        entity="review",
        entity_id=review.id,
        actor_user_id=moderator_id,
        data={
            "product_id": str(review.product_id),
            "order_item_id": str(review.order_item_id),
            "reason": review.hidden_reason,
        },
    )
    session.commit()
    session.refresh(review)
    return review


def unhide_review(
    session: Session,
    *,
    review_id: uuid.UUID,
    moderator_id: uuid.UUID,
    now: datetime | None = None,
) -> Review:
    review = session.get(Review, review_id)
    if review is None:
        raise ReviewNotFound("Review not found")

    timestamp = now or get_datetime_utc()
    review.hidden_at = None
    review.hidden_by_user_id = None
    review.hidden_reason = None
    review.updated_at = timestamp
    session.add(review)
    record_audit(
        session,
        action=AUDIT_ACTION_REVIEW_UNHIDDEN,
        entity="review",
        entity_id=review.id,
        actor_user_id=moderator_id,
        data={"product_id": str(review.product_id)},
    )
    session.commit()
    session.refresh(review)
    return review
