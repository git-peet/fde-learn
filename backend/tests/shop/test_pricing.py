"""Unit tests for the pure cart money arithmetic (P2.1/P2.2)."""

from dataclasses import dataclass

import pytest

from app.shop.pricing import (
    FREE_SHIPPING_THRESHOLD_CENTS,
    SHIPPING_FLAT_CENTS,
    cart_totals,
    discount_for,
    line_total_cents,
    order_totals,
    shipping_cents_for,
)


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


def test_shipping_is_flat_below_the_threshold() -> None:
    assert shipping_cents_for(FREE_SHIPPING_THRESHOLD_CENTS - 1) == (
        SHIPPING_FLAT_CENTS
    )


def test_shipping_is_free_at_the_threshold() -> None:
    assert shipping_cents_for(FREE_SHIPPING_THRESHOLD_CENTS) == 0


def test_shipping_is_free_above_the_threshold() -> None:
    assert shipping_cents_for(20_000) == 0


def test_shipping_is_zero_for_an_empty_order() -> None:
    assert shipping_cents_for(0) == 0


def test_order_totals_add_shipping() -> None:
    totals = order_totals([(2000, 1)], None)

    assert totals.subtotal_cents == 2000
    assert totals.discount_cents == 0
    assert totals.shipping_cents == SHIPPING_FLAT_CENTS
    assert totals.total_cents == 2495


def test_order_totals_measure_the_threshold_after_discount() -> None:
    # 6000 - 25% = 4500, below the threshold, so shipping is charged.
    below = order_totals(
        [(6000, 1)], StubCoupon(discount_type="percent", percent_off=25)
    )
    assert below.discount_cents == 1500
    assert below.shipping_cents == SHIPPING_FLAT_CENTS
    assert below.total_cents == 4995

    # 10 000 - 25% = 7500, above the threshold, so shipping is free.
    above = order_totals(
        [(10_000, 1)], StubCoupon(discount_type="percent", percent_off=25)
    )
    assert above.shipping_cents == 0
    assert above.total_cents == 7500


def test_order_totals_free_shipping_at_exactly_the_threshold() -> None:
    totals = order_totals([(5000, 1)], None)

    assert totals.shipping_cents == 0
    assert totals.total_cents == 5000
