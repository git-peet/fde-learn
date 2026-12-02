"""Coupon applicability and the guarded usage reservation.

``coupon_problem`` answers "may this coupon be used right now?" without side
effects. ``reserve_coupon_use`` is the only code allowed to increment
``used_count``; it guards the cap in SQL so two concurrent checkouts cannot
exceed ``max_uses``.

Reservation happens at checkout (Phase 3), not when a coupon is applied to a
cart: a cart has no expiry, so reserving at cart time would let a shopper hold
the last use of a limited coupon indefinitely.
"""

import uuid
from datetime import datetime

from sqlalchemy import update
from sqlmodel import Session, col, or_

from app.shop.models import Coupon

NOT_YET_VALID = "not_yet_valid"
EXPIRED = "expired"
EXHAUSTED = "exhausted"

COUPON_PROBLEMS = {
    NOT_YET_VALID: "This coupon is not valid yet",
    EXPIRED: "This coupon has expired",
    EXHAUSTED: "This coupon has been used up",
}


def coupon_problem(coupon: Coupon, now: datetime) -> str | None:
    """Return a problem code when the coupon cannot be used, else ``None``."""
    if now < coupon.valid_from:
        return NOT_YET_VALID
    if coupon.valid_until is not None and now >= coupon.valid_until:
        return EXPIRED
    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        return EXHAUSTED
    return None


def reserve_coupon_use(session: Session, coupon_id: uuid.UUID) -> bool:
    """Atomically claim one use of a coupon.

    Returns ``False`` when ``max_uses`` is already reached, so the caller
    (checkout) can refuse the order. The caller owns the transaction and must
    commit or roll back; this function never commits.
    """
    statement = (
        update(Coupon)
        .where(
            col(Coupon.id) == coupon_id,
            or_(
                col(Coupon.max_uses).is_(None),
                col(Coupon.used_count) < col(Coupon.max_uses),
            ),
        )
        .values(used_count=col(Coupon.used_count) + 1)
    )
    return bool(session.exec(statement).rowcount)


def release_coupon_use(session: Session, coupon_id: uuid.UUID) -> bool:
    """Give one claimed use back, e.g. when checkout is compensated.

    Guarded so the counter cannot go below zero. The caller owns the
    transaction and must commit or roll back.
    """
    statement = (
        update(Coupon)
        .where(
            col(Coupon.id) == coupon_id,
            col(Coupon.used_count) > 0,
        )
        .values(used_count=col(Coupon.used_count) - 1)
    )
    return bool(session.exec(statement).rowcount)
