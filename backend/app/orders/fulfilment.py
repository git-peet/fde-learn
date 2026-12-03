"""Admin fulfilment transitions: ship, deliver and cancel a paid order.

Every helper mutates only; the route owns the transaction. The state machine is
consulted first, so an illegal move raises ``InvalidTransition`` (an HTTP 409
conflict) before anything is written. Each transition records exactly one audit
row and one outbox event in the same transaction as the status change.
"""

import uuid
from datetime import datetime

from sqlmodel import Session, col, select

from app.audit.service import record_audit
from app.models import get_datetime_utc
from app.orders.checkout import apply_cancellation
from app.orders.models import Order
from app.orders.state import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_DELIVERED,
    ORDER_STATUS_PAID,
    ORDER_STATUS_SHIPPED,
    CheckoutConflict,
    require_transition,
)
from app.outbox.events import (
    CANCELLATION_REASON_ADMIN,
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_DELIVERED,
    OUTBOX_ORDER_SHIPPED,
)
from app.outbox.service import record_outbox_event
from app.payments.models import Payment


def _advance(
    session: Session,
    order: Order,
    *,
    target: str,
    event_type: str,
    actor_user_id: uuid.UUID,
    now: datetime | None,
) -> Order:
    require_transition(order.status, target)
    previous_status = order.status
    timestamp = now or get_datetime_utc()
    order.status = target
    order.updated_at = timestamp
    session.add(order)

    record_audit(
        session,
        action=event_type,
        entity="order",
        entity_id=order.id,
        actor_user_id=actor_user_id,
        data={"previous_status": previous_status, "status": target},
    )
    record_outbox_event(
        session,
        event_type=event_type,
        entity="order",
        entity_id=order.id,
        payload={
            "order_id": str(order.id),
            "previous_status": previous_status,
            "status": target,
        },
    )
    return order


def ship_order(
    session: Session,
    order: Order,
    *,
    actor_user_id: uuid.UUID,
    now: datetime | None = None,
) -> Order:
    """paid -> shipped."""
    return _advance(
        session,
        order,
        target=ORDER_STATUS_SHIPPED,
        event_type=OUTBOX_ORDER_SHIPPED,
        actor_user_id=actor_user_id,
        now=now,
    )


def deliver_order(
    session: Session,
    order: Order,
    *,
    actor_user_id: uuid.UUID,
    now: datetime | None = None,
) -> Order:
    """shipped -> delivered."""
    return _advance(
        session,
        order,
        target=ORDER_STATUS_DELIVERED,
        event_type=OUTBOX_ORDER_DELIVERED,
        actor_user_id=actor_user_id,
        now=now,
    )


def payment_status_of(session: Session, order_id: uuid.UUID) -> str | None:
    """The latest payment attempt's status, for the cancellation audit trail."""
    return session.exec(
        select(Payment.status)
        .where(col(Payment.order_id) == order_id)
        .order_by(col(Payment.created_at).desc())
        .limit(1)
    ).first()


def admin_cancel_order(
    session: Session,
    order: Order,
    *,
    actor_user_id: uuid.UUID,
    now: datetime | None = None,
) -> Order:
    """paid -> cancelled: restock and release the coupon, but do not refund.

    Refunds arrive in P4.5, so the audit row and event payload record the
    payment status: an order cancelled while its payment is still ``succeeded``
    is an explicit reconciliation gap rather than a silent one.
    """
    # Pending orders belong to the customer route; an administrator cancels a
    # paid order (restock now, refund from P4.5).
    if order.status != ORDER_STATUS_PAID:
        raise CheckoutConflict(
            "Only a paid order can be cancelled by an administrator."
        )
    previous_status = order.status
    settled_status = payment_status_of(session, order.id)
    if settled_status == "succeeded":
        # Money moved: a settled paid order must be refunded, not cancelled.
        raise CheckoutConflict(
            "A paid order with a settled payment must be refunded, not cancelled"
        )
    require_transition(order.status, ORDER_STATUS_CANCELLED)

    apply_cancellation(session, order, reason=CANCELLATION_REASON_ADMIN, now=now)

    record_audit(
        session,
        action=OUTBOX_ORDER_CANCELLED,
        entity="order",
        entity_id=order.id,
        actor_user_id=actor_user_id,
        data={
            "reason": CANCELLATION_REASON_ADMIN,
            "previous_status": previous_status,
            "payment_status": settled_status,
        },
    )
    return order
