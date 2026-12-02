"""Tests for coupon rules and the guarded reservation helper (P2.1/P2.2)."""

import uuid
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlmodel import Session, col, delete

from app.shop.coupons import (
    EXHAUSTED,
    EXPIRED,
    NOT_YET_VALID,
    coupon_problem,
    release_coupon_use,
    reserve_coupon_use,
)
from app.shop.models import Coupon

# Reference "now" slightly ahead of the clock: rows created moments ago get
# their valid_from from the database default, so a plain datetime.now() captured
# at import time would be *before* it and look "not yet valid".
NOW = datetime.now(UTC) + timedelta(minutes=5)


@pytest.fixture()
def make_coupon(db: Session) -> Generator[Callable[..., Coupon]]:
    created: list[uuid.UUID] = []

    def factory(**overrides: Any) -> Coupon:
        values: dict[str, Any] = {
            "code": f"C{uuid.uuid4().hex[:8].upper()}",
            "discount_type": "percent",
            "percent_off": 10,
        }
        values.update(overrides)
        coupon = Coupon(**values)
        db.add(coupon)
        db.commit()
        db.refresh(coupon)
        created.append(coupon.id)
        return coupon

    try:
        yield factory
    finally:
        for coupon_id in created:
            db.exec(delete(Coupon).where(col(Coupon.id) == coupon_id))
        db.commit()


def used_count(db: Session, coupon: Coupon) -> int:
    db.expire_all()
    refreshed = db.get(Coupon, coupon.id)
    assert refreshed is not None
    return refreshed.used_count


def test_a_current_coupon_has_no_problem(make_coupon: Callable[..., Coupon]) -> None:
    coupon = make_coupon()

    assert coupon_problem(coupon, NOW) is None


def test_future_coupon_is_not_yet_valid(
    make_coupon: Callable[..., Coupon],
) -> None:
    coupon = make_coupon(valid_from=NOW + timedelta(days=1))

    assert coupon_problem(coupon, NOW) == NOT_YET_VALID


def test_past_coupon_is_expired(make_coupon: Callable[..., Coupon]) -> None:
    coupon = make_coupon(valid_until=NOW - timedelta(seconds=1))

    assert coupon_problem(coupon, NOW) == EXPIRED


def test_coupon_at_its_use_cap_is_exhausted(
    make_coupon: Callable[..., Coupon],
) -> None:
    coupon = make_coupon(max_uses=1, used_count=1)

    assert coupon_problem(coupon, NOW) == EXHAUSTED


def test_unlimited_coupon_is_never_exhausted(
    make_coupon: Callable[..., Coupon],
) -> None:
    coupon = make_coupon(max_uses=None, used_count=10_000)

    assert coupon_problem(coupon, NOW) is None


def test_reservation_increments_once_and_stops_at_the_cap(
    db: Session, make_coupon: Callable[..., Coupon]
) -> None:
    coupon = make_coupon(max_uses=2)

    assert reserve_coupon_use(db, coupon.id) is True
    db.commit()
    assert reserve_coupon_use(db, coupon.id) is True
    db.commit()
    assert reserve_coupon_use(db, coupon.id) is False
    db.commit()

    assert used_count(db, coupon) == 2


def test_reservation_on_an_unlimited_coupon_always_succeeds(
    db: Session, make_coupon: Callable[..., Coupon]
) -> None:
    coupon = make_coupon(max_uses=None)

    for expected in range(1, 4):
        assert reserve_coupon_use(db, coupon.id) is True
        db.commit()
        assert used_count(db, coupon) == expected


def test_reservation_for_an_unknown_coupon_returns_false(db: Session) -> None:
    assert reserve_coupon_use(db, uuid.uuid4()) is False


def test_release_gives_a_use_back(
    db: Session, make_coupon: Callable[..., Coupon]
) -> None:
    coupon = make_coupon(max_uses=3)
    assert reserve_coupon_use(db, coupon.id) is True
    db.commit()
    assert used_count(db, coupon) == 1

    assert release_coupon_use(db, coupon.id) is True
    db.commit()

    assert used_count(db, coupon) == 0


def test_release_never_goes_below_zero(
    db: Session, make_coupon: Callable[..., Coupon]
) -> None:
    coupon = make_coupon()

    assert release_coupon_use(db, coupon.id) is False
    db.commit()

    assert used_count(db, coupon) == 0


def test_reserve_then_release_keeps_the_counter_consistent(
    db: Session, make_coupon: Callable[..., Coupon]
) -> None:
    coupon = make_coupon(max_uses=1)

    assert reserve_coupon_use(db, coupon.id) is True
    db.commit()
    assert reserve_coupon_use(db, coupon.id) is False
    assert release_coupon_use(db, coupon.id) is True
    db.commit()

    assert used_count(db, coupon) == 0
    assert reserve_coupon_use(db, coupon.id) is True
    db.commit()
