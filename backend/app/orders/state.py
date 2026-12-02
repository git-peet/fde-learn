"""The authoritative order-status machine: a pure table with no I/O.

This module answers exactly one question: which order-status transitions exist.
It imports no database, ORM, session or payment-provider code, so it can be read,
reasoned about and tested in isolation.

Which state a caller is willing to act on stays the caller's policy. For
example, the payment webhook settles only orders that are still ``pending``;
the table still allows ``paid -> cancelled`` for an operator cancellation.

``refund_requested`` may be rejected back to the status the order had before the
request, which is one of :data:`REFUND_REJECTION_TARGETS`. The stored previous
status lives on the refund request (P4.5); this module only publishes the legal
targets.
"""

ORDER_STATUS_PENDING = "pending"
ORDER_STATUS_PAID = "paid"
ORDER_STATUS_CANCELLED = "cancelled"
ORDER_STATUS_SHIPPED = "shipped"
ORDER_STATUS_DELIVERED = "delivered"
ORDER_STATUS_REFUND_REQUESTED = "refund_requested"
ORDER_STATUS_REFUNDED = "refunded"

# Every status the ``order.status`` column accepts, in column order. The CHECK
# constraint is derived from this tuple, so the column and the table below
# cannot drift apart.
ORDER_STATUSES: tuple[str, ...] = (
    ORDER_STATUS_PENDING,
    ORDER_STATUS_PAID,
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_SHIPPED,
    ORDER_STATUS_DELIVERED,
    ORDER_STATUS_REFUND_REQUESTED,
    ORDER_STATUS_REFUNDED,
)

# Where a rejected refund request may return the order.
REFUND_REJECTION_TARGETS: frozenset[str] = frozenset(
    {ORDER_STATUS_PAID, ORDER_STATUS_SHIPPED, ORDER_STATUS_DELIVERED}
)

# From-status to the only statuses it may become. ``cancelled`` and ``refunded``
# are terminal.
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    ORDER_STATUS_PENDING: frozenset({ORDER_STATUS_PAID, ORDER_STATUS_CANCELLED}),
    ORDER_STATUS_PAID: frozenset(
        {ORDER_STATUS_SHIPPED, ORDER_STATUS_CANCELLED, ORDER_STATUS_REFUND_REQUESTED}
    ),
    ORDER_STATUS_SHIPPED: frozenset(
        {ORDER_STATUS_DELIVERED, ORDER_STATUS_REFUND_REQUESTED}
    ),
    ORDER_STATUS_DELIVERED: frozenset({ORDER_STATUS_REFUND_REQUESTED}),
    ORDER_STATUS_REFUND_REQUESTED: frozenset({ORDER_STATUS_REFUNDED})
    | REFUND_REJECTION_TARGETS,
    ORDER_STATUS_CANCELLED: frozenset(),
    ORDER_STATUS_REFUNDED: frozenset(),
}

_UNKNOWN_STATUS = "<unknown>"


class CheckoutConflict(Exception):
    """A request precondition failed; nothing was written.

    The checkout route maps this (and its subclasses) to HTTP 409.
    """

    def __init__(self, detail: str, status_code: int = 409) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class InvalidTransition(CheckoutConflict):
    """An order-status change the state machine does not allow."""

    def __init__(self, current: str, target: str) -> None:
        super().__init__(f"Cannot move an order from {current} to {target}.")
        self.current = current
        self.target = target


def allowed_targets(current: str) -> frozenset[str]:
    """Targets reachable from ``current``.

    An unknown status is a programming error, not a conflict, so it raises
    :class:`InvalidTransition` instead of quietly returning an empty set.
    """
    targets = ALLOWED_TRANSITIONS.get(current)
    if targets is None:
        raise InvalidTransition(current, _UNKNOWN_STATUS)
    return targets


def can_transition(current: str, target: str) -> bool:
    return target in allowed_targets(current)


def require_transition(current: str, target: str) -> None:
    """Raise :class:`InvalidTransition` (HTTP 409) unless the move is allowed."""
    if not can_transition(current, target):
        raise InvalidTransition(current, target)


def is_refund_rejection_target(status: str) -> bool:
    return status in REFUND_REJECTION_TARGETS


def order_status_check() -> str:
    """The CHECK expression for ``order.status``, derived from the table."""
    allowed = ", ".join(f"'{status}'" for status in ORDER_STATUSES)
    return f"status IN ({allowed})"
