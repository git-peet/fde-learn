"""Pure money arithmetic for carts and coupons.

All amounts are integer cents. Nothing here touches the database, so the rules
can be tested directly: a discount never exceeds the subtotal and a total is
never negative.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

# Shipping rules for a Dutch/EUR shop: one flat fee, waived above a threshold
# measured on the subtotal *after* discount.
SHIPPING_FLAT_CENTS = 495
FREE_SHIPPING_THRESHOLD_CENTS = 5000


class Discount(Protocol):
    """The shape a coupon needs to satisfy; the ORM model fits it."""

    discount_type: str
    percent_off: int | None
    amount_off_cents: int | None


@dataclass(frozen=True)
class CartTotals:
    subtotal_cents: int
    discount_cents: int
    total_cents: int


def line_total_cents(unit_price_cents: int, quantity: int) -> int:
    """Price of one cart line in cents."""
    return unit_price_cents * quantity


def discount_for(subtotal_cents: int, coupon: Discount | None) -> int:
    """Discount in cents, clamped to the subtotal and never negative."""
    if coupon is None or subtotal_cents <= 0:
        return 0

    if coupon.discount_type == "percent":
        percent = coupon.percent_off or 0
        if percent <= 0:
            return 0
        return min(subtotal_cents, subtotal_cents * percent // 100)

    amount = coupon.amount_off_cents or 0
    if amount <= 0:
        return 0
    return min(amount, subtotal_cents)


def cart_totals(
    lines: Iterable[tuple[int, int]], coupon: Discount | None
) -> CartTotals:
    """Totals for ``(unit_price_cents, quantity)`` pairs."""
    subtotal = sum(
        line_total_cents(unit_price_cents, quantity)
        for unit_price_cents, quantity in lines
    )
    discount = discount_for(subtotal, coupon)
    return CartTotals(
        subtotal_cents=subtotal,
        discount_cents=discount,
        total_cents=subtotal - discount,
    )


@dataclass(frozen=True)
class OrderTotals:
    subtotal_cents: int
    discount_cents: int
    shipping_cents: int
    total_cents: int


def shipping_cents_for(discounted_subtotal_cents: int) -> int:
    """Flat shipping, waived once the discounted subtotal reaches the threshold."""
    if discounted_subtotal_cents <= 0:
        return 0
    if discounted_subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS:
        return 0
    return SHIPPING_FLAT_CENTS


def order_totals(
    lines: Iterable[tuple[int, int]], coupon: Discount | None
) -> OrderTotals:
    """Totals frozen onto an order: subtotal, discount, shipping and total."""
    subtotal = sum(
        line_total_cents(unit_price_cents, quantity)
        for unit_price_cents, quantity in lines
    )
    discount = discount_for(subtotal, coupon)
    shipping = shipping_cents_for(subtotal - discount)
    return OrderTotals(
        subtotal_cents=subtotal,
        discount_cents=discount,
        shipping_cents=shipping,
        total_cents=subtotal - discount + shipping,
    )
