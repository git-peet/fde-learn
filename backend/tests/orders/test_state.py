"""The order state machine is the single authority on status transitions."""

import uuid
from unittest.mock import MagicMock

import pytest

from app.orders.checkout import apply_cancellation
from app.orders.models import Order
from app.orders.state import (
    ORDER_STATUSES,
    REFUND_REJECTION_TARGETS,
    CheckoutConflict,
    InvalidTransition,
    allowed_targets,
    can_transition,
    is_refund_rejection_target,
    require_transition,
)

(
    PENDING,
    PAID,
    CANCELLED,
    SHIPPED,
    DELIVERED,
    REFUND_REQUESTED,
    REFUNDED,
) = ORDER_STATUSES

# Spelled out independently of the implementation: this set is the contract.
EXPECTED_TRANSITIONS = {
    (PENDING, PAID),
    (PENDING, CANCELLED),
    (PAID, SHIPPED),
    (PAID, CANCELLED),
    (SHIPPED, DELIVERED),
    (PAID, REFUND_REQUESTED),
    (SHIPPED, REFUND_REQUESTED),
    (DELIVERED, REFUND_REQUESTED),
    (REFUND_REQUESTED, REFUNDED),
    (REFUND_REQUESTED, PAID),
    (REFUND_REQUESTED, SHIPPED),
    (REFUND_REQUESTED, DELIVERED),
}


@pytest.mark.parametrize(("current", "target"), sorted(EXPECTED_TRANSITIONS))
def test_every_allowed_transition_is_accepted(current: str, target: str) -> None:
    assert can_transition(current, target) is True
    assert target in allowed_targets(current)
    require_transition(current, target)  # must not raise


def test_the_whole_matrix_matches_the_contract() -> None:
    for current in ORDER_STATUSES:
        for target in ORDER_STATUSES:
            allowed = (current, target) in EXPECTED_TRANSITIONS
            assert can_transition(current, target) is allowed, (current, target)

            if allowed:
                require_transition(current, target)
                continue

            with pytest.raises(InvalidTransition) as excinfo:
                require_transition(current, target)

            assert isinstance(excinfo.value, CheckoutConflict)
            assert excinfo.value.status_code == 409
            assert excinfo.value.current == current
            assert excinfo.value.target == target
            assert excinfo.value.detail == (
                f"Cannot move an order from {current} to {target}."
            )


def test_forbidden_pairs_are_rejected_through_the_conflict_path() -> None:
    # The checkout route maps CheckoutConflict (and subclasses) to HTTP 409.
    assert issubclass(InvalidTransition, CheckoutConflict)

    with pytest.raises(CheckoutConflict) as excinfo:
        require_transition(PENDING, SHIPPED)

    assert excinfo.value.status_code == 409
    assert isinstance(excinfo.value, InvalidTransition)


def test_cancelled_and_refunded_are_terminal() -> None:
    assert allowed_targets(CANCELLED) == frozenset()
    assert allowed_targets(REFUNDED) == frozenset()
    for target in ORDER_STATUSES:
        assert can_transition(CANCELLED, target) is False
        assert can_transition(REFUNDED, target) is False


def test_an_unknown_status_is_a_bug_not_a_silent_false() -> None:
    with pytest.raises(InvalidTransition):
        can_transition("bogus", PAID)

    with pytest.raises(InvalidTransition):
        allowed_targets("bogus")


def test_a_rejected_refund_returns_to_the_stored_status() -> None:
    assert REFUND_REJECTION_TARGETS == frozenset({PAID, SHIPPED, DELIVERED})

    for previous in REFUND_REJECTION_TARGETS:
        assert is_refund_rejection_target(previous) is True
        assert can_transition(REFUND_REQUESTED, previous) is True

    # Approval, not rejection.
    assert can_transition(REFUND_REQUESTED, REFUNDED) is True

    # A previous status outside the machine's set is not restorable.
    assert is_refund_rejection_target(PENDING) is False
    assert can_transition(REFUND_REQUESTED, PENDING) is False
    assert can_transition(REFUND_REQUESTED, CANCELLED) is False


def test_apply_cancellation_refuses_a_shipped_order_before_any_io() -> None:
    # paid -> cancelled is legal; a shipped order cannot be cancelled.
    order = Order(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        status=SHIPPED,
        subtotal_cents=1000,
        total_cents=1000,
        shipping_full_name="Ada Lovelace",
        shipping_line1="Keizersgracht 1",
        shipping_city="Amsterdam",
        shipping_postal_code="1015 CJ",
        shipping_country="NL",
        idempotency_key="state-machine-test",
    )
    session = MagicMock()

    with pytest.raises(InvalidTransition) as excinfo:
        apply_cancellation(session, order, reason="payment_failure")

    assert (excinfo.value.current, excinfo.value.target) == (SHIPPED, CANCELLED)
    # Validation happens first: the restock, coupon and status writes are never
    # reached, so a forbidden cancellation changes nothing.
    assert session.mock_calls == []
    assert order.status == SHIPPED
