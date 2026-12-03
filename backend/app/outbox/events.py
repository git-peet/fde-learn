"""The event vocabulary published by the order lifecycle.

Only the transitions that exist publish events today: order creation, payment
settlement and cancellation. The remaining names are declared now so P4.4
(shipping and delivery) and P4.5 (refunds) publish the same contract instead of
inventing new strings.
"""

OUTBOX_ORDER_CREATED = "order_created"
OUTBOX_ORDER_PAID = "order_paid"
OUTBOX_ORDER_CANCELLED = "order_cancelled"
OUTBOX_ORDER_SHIPPED = "order_shipped"
OUTBOX_ORDER_DELIVERED = "order_delivered"
OUTBOX_REFUND_REQUESTED = "refund_requested"
OUTBOX_REFUND_APPROVED = "refund_approved"
OUTBOX_REFUND_REJECTED = "refund_rejected"
OUTBOX_REFUND_WITHDRAWN = "refund_withdrawn"

# The full declared set, used to reject typos when a row is written.
EVENT_TYPES: tuple[str, ...] = (
    OUTBOX_ORDER_CREATED,
    OUTBOX_ORDER_PAID,
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_SHIPPED,
    OUTBOX_ORDER_DELIVERED,
    OUTBOX_REFUND_REQUESTED,
    OUTBOX_REFUND_APPROVED,
    OUTBOX_REFUND_REJECTED,
    OUTBOX_REFUND_WITHDRAWN,
)

# The subset with a call site today.
PUBLISHED_EVENT_TYPES: tuple[str, ...] = (
    OUTBOX_ORDER_CREATED,
    OUTBOX_ORDER_PAID,
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_SHIPPED,
    OUTBOX_ORDER_DELIVERED,
    OUTBOX_REFUND_REQUESTED,
    OUTBOX_REFUND_APPROVED,
    OUTBOX_REFUND_REJECTED,
    OUTBOX_REFUND_WITHDRAWN,
)

# Why an order was cancelled. customer and admin are reserved for P4.3/P4.4.
CANCELLATION_REASON_PAYMENT_FAILURE = "payment_failure"
CANCELLATION_REASON_EXPIRY = "expiry"
CANCELLATION_REASON_CUSTOMER = "customer"
CANCELLATION_REASON_ADMIN = "admin"

CANCELLATION_REASONS: frozenset[str] = frozenset(
    {
        CANCELLATION_REASON_PAYMENT_FAILURE,
        CANCELLATION_REASON_EXPIRY,
        CANCELLATION_REASON_CUSTOMER,
        CANCELLATION_REASON_ADMIN,
    }
)
