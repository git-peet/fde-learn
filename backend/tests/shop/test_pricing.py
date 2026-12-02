"""Unit tests for the pure cart money arithmetic (P2.1/P2.2)."""

from dataclasses import dataclass

import pytest

from app.shop.pricing import cart_totals, discount_for, line_total_cents


@dataclass(frozen=True)
class StubCoupon:
    discount_type: str
    percent_off: int | None = None
    amount_off_cents: int | None = None


def test_line_total_multiplies_unit_price_and_quantity() -> None:
    assert line_total_cents(1890, 3) == 5670


def test_no_coupon_means_no_discount() -> None:
    assert discount_for(2500, None) == 0


def test_percent_discount_floors_to_whole_cents() -> None:
    coupon = StubCoupon(discount_type="percent", percent_off=33)

    assert discount_for(1001, coupon) == 330


def test_percent_discount_of_one_hundred_is_the_subtotal() -> None:
    coupon = StubCoupon(discount_type="percent", percent_off=100)

    assert discount_for(4321, coupon) == 4321


def test_amount_discount_is_never_larger_than_the_subtotal() -> None:
    coupon = StubCoupon(discount_type="amount", amount_off_cents=5000)

    assert discount_for(1200, coupon) == 1200


def test_amount_discount_below_subtotal_is_used_as_is() -> None:
    coupon = StubCoupon(discount_type="amount", amount_off_cents=750)

    assert discount_for(1200, coupon) == 750


@pytest.mark.parametrize("subtotal", [0, -100])
def test_discount_is_zero_for_non_positive_subtotals(subtotal: int) -> None:
    coupon = StubCoupon(discount_type="percent", percent_off=50)

    assert discount_for(subtotal, coupon) == 0


def test_cart_totals_without_a_coupon() -> None:
    totals = cart_totals([(1890, 2), (500, 1)], None)

    assert totals.subtotal_cents == 4280
    assert totals.discount_cents == 0
    assert totals.total_cents == 4280


def test_cart_totals_apply_the_coupon_and_never_go_negative() -> None:
    totals = cart_totals(
        [(1000, 1)], StubCoupon(discount_type="amount", amount_off_cents=9999)
    )

    assert totals.subtotal_cents == 1000
    assert totals.discount_cents == 1000
    assert totals.total_cents == 0


def test_empty_cart_totals_are_zero() -> None:
    totals = cart_totals([], StubCoupon(discount_type="percent", percent_off=10))

    assert totals.subtotal_cents == 0
    assert totals.discount_cents == 0
    assert totals.total_cents == 0
