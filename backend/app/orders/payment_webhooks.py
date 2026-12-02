"""Settling provider payment webhooks exactly once.

Order of operations for one event:

1. verify the signature (no database),
2. read the payment and order, then end the read transaction,
3. call the provider ``confirm`` (and ``refund_payment`` for a late success)
   with no transaction open,
4. settle in one write transaction: processed-event marker, **the order row
   locked with FOR UPDATE**, payment status, order status, cart conversion or
   cancellation, audit row; commit.

The marker insert is the replay gate. Because it happens inside the same
transaction as the effects, an event can never be marked without being applied
or applied without being marked.

The order lock is what makes expiry (P3.4) and the webhook mutually exclusive.
If the locked row turns out to be ``cancelled`` while no refund was issued yet
(the order was cancelled between the read and the write), the transaction is
rolled back -- marker included -- the payment is refunded outside the
transaction and the settlement is retried once. The order can only move
``pending -> paid`` or ``pending -> cancelled``, so the retry is stable.

State handling is three explicit local guards (pending -> paid,
pending -> cancelled, cancelled + late success -> refund only). The general
order state machine arrives with P4.1; these guards exist here because the
webhook is the first code that moves an order.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.audit.service import record_audit
from app.models import get_datetime_utc
from app.orders.checkout import apply_cancellation
from app.orders.models import Order
from app.orders.state import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_PAID,
    ORDER_STATUS_PENDING,
    require_transition,
)
from app.outbox.events import (
    CANCELLATION_REASON_PAYMENT_FAILURE,
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_PAID,
)
from app.outbox.service import record_outbox_event
from app.payments.base import (
    ConfirmationResult,
    ConfirmationStatus,
    PaymentProvider,
    RefundResult,
    WebhookEvent,
)
from app.payments.models import Payment, ProcessedWebhookEvent
from app.payments.signatures import verify_signature
from app.shop.models import (
    CART_STATUS_CHECKED_OUT,
    CART_STATUS_OPEN,
    Cart,
    CartItem,
)


class InvalidSignature(Exception):
    """The signature header does not match the body."""


class InvalidPayload(Exception):
    """The body is not a valid webhook payload."""


@dataclass(frozen=True)
class WebhookOutcome:
    status: str  # "processed" | "ignored"
    action: str  # "paid" | "cancelled" | "refunded" | "none"


def refund_request_id_for(payment_id: uuid.UUID) -> uuid.UUID:
    """Stable refund idempotency key, so a duplicate delivery cannot refund twice."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"late-payment-refund:{payment_id}")


def _payload(raw_body: bytes) -> tuple[str, str]:
    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise InvalidPayload("Body is not valid JSON") from exc
    if not isinstance(data, dict):
        raise InvalidPayload("Body must be a JSON object")

    event_id = data.get("event_id")
    reference = data.get("payment_reference")
    if not isinstance(event_id, str) or not 1 <= len(event_id) <= 200:
        raise InvalidPayload("event_id must be a string of 1-200 characters")
    if not isinstance(reference, str) or not 1 <= len(reference) <= 200:
        raise InvalidPayload("payment_reference must be a string of 1-200 characters")
    return event_id, reference


def _convert_cart(session: Session, user_id: uuid.UUID, now: datetime) -> None:
    """Close the open cart that produced a now-paid order."""
    cart = session.exec(
        select(Cart).where(
            col(Cart.user_id) == user_id, col(Cart.status) == CART_STATUS_OPEN
        )
    ).first()
    if cart is None:
        return

    session.exec(delete(CartItem).where(col(CartItem.cart_id) == cart.id))
    cart.status = CART_STATUS_CHECKED_OUT
    cart.coupon_id = None
    cart.updated_at = now
    session.add(cart)


def _refund(
    provider: PaymentProvider, payment_reference: str, payment_id: uuid.UUID
) -> RefundResult:
    return provider.refund_payment(
        payment_reference=payment_reference,
        refund_request_id=refund_request_id_for(payment_id),
    )


def _settle(
    session: Session,
    *,
    provider_name: str,
    event_id: str,
    payment_id: uuid.UUID | None,
    confirmation: ConfirmationResult,
    refund: RefundResult | None,
) -> WebhookOutcome | None:
    """Apply one event. Returns None when a refund must be issued first."""
    now = get_datetime_utc()
    try:
        session.add(
            ProcessedWebhookEvent(provider=provider_name, provider_event_id=event_id)
        )
        session.flush()
    except IntegrityError:
        session.rollback()
        return WebhookOutcome(status="ignored", action="none")

    payment = session.get(Payment, payment_id) if payment_id else None
    order: Order | None = None
    if payment is not None:
        order = session.exec(
            select(Order).where(col(Order.id) == payment.order_id).with_for_update()
        ).one_or_none()

    if payment is None or order is None:
        session.commit()
        return WebhookOutcome(status="processed", action="none")

    if confirmation.status is ConfirmationStatus.SUCCEEDED:
        # Settlement policy: only a still-pending order can be granted paid.
        # The state machine is the authority on whether that move is legal.
        if order.status == ORDER_STATUS_PENDING:
            require_transition(order.status, ORDER_STATUS_PAID)
            payment.status = "succeeded"
            payment.updated_at = now
            order.status = ORDER_STATUS_PAID
            order.updated_at = now
            session.add(payment)
            session.add(order)
            _convert_cart(session, order.user_id, now)
            record_audit(
                session,
                action=OUTBOX_ORDER_PAID,
                entity="order",
                entity_id=order.id,
                data={
                    "payment_id": str(payment.id),
                    "amount_cents": payment.amount_cents,
                },
            )
            record_outbox_event(
                session,
                event_type=OUTBOX_ORDER_PAID,
                entity="order",
                entity_id=order.id,
                payload={
                    "order_id": str(order.id),
                    "payment_id": str(payment.id),
                    "amount_cents": payment.amount_cents,
                    "currency": payment.currency,
                },
            )
            session.commit()
            return WebhookOutcome(status="processed", action="paid")

        if order.status == ORDER_STATUS_CANCELLED:
            if payment.status == "refunded":
                session.commit()
                return WebhookOutcome(status="processed", action="none")
            if refund is None:
                # Cancelled between the read phase and this lock: refund first.
                session.rollback()
                return None
            payment.status = "refunded"
            payment.updated_at = now
            session.add(payment)
            record_audit(
                session,
                action="late_payment_refunded",
                entity="payment",
                entity_id=payment.id,
                data={
                    "order_id": str(order.id),
                    "provider_reference": payment.provider_reference,
                    "refund_reference": refund.refund_reference,
                    "refund_status": refund.status.value,
                },
            )
            session.commit()
            return WebhookOutcome(status="processed", action="refunded")

        session.commit()
        return WebhookOutcome(status="processed", action="none")

    if (
        confirmation.status is ConfirmationStatus.FAILED
        and order.status == ORDER_STATUS_PENDING
    ):
        payment.status = "failed"
        payment.updated_at = now
        session.add(payment)
        previous_status = order.status
        apply_cancellation(
            session, order, reason=CANCELLATION_REASON_PAYMENT_FAILURE, now=now
        )
        record_audit(
            session,
            action=OUTBOX_ORDER_CANCELLED,
            entity="order",
            entity_id=order.id,
            data={
                "reason": CANCELLATION_REASON_PAYMENT_FAILURE,
                "previous_status": previous_status,
            },
        )
        session.commit()
        return WebhookOutcome(status="processed", action="cancelled")

    session.commit()
    return WebhookOutcome(status="processed", action="none")


def handle_payment_event(
    session: Session,
    *,
    provider: PaymentProvider,
    raw_body: bytes,
    signature: str | None,
) -> WebhookOutcome:
    """Verify, confirm and settle one provider event."""
    secret = getattr(provider, "webhook_secret", None)
    if not secret or not verify_signature(secret, raw_body, signature):
        raise InvalidSignature("Invalid webhook signature")

    event_id, payment_reference = _payload(raw_body)

    # Read phase: capture plain values so nothing lazy-loads after the rollback.
    payment = session.exec(
        select(Payment).where(col(Payment.provider_reference) == payment_reference)
    ).first()
    payment_id = payment.id if payment is not None else None
    read_status: str | None = None
    if payment is not None:
        order = session.get(Order, payment.order_id)
        read_status = order.status if order is not None else None
    session.rollback()

    # Provider phase: no transaction open.
    event = WebhookEvent(
        provider=provider.name,
        event_id=event_id,
        payment_reference=payment_reference,
    )
    confirmation = provider.confirm(event=event)

    refund: RefundResult | None = None
    if (
        payment_id is not None
        and read_status == ORDER_STATUS_CANCELLED
        and confirmation.status is ConfirmationStatus.SUCCEEDED
    ):
        refund = _refund(provider, payment_reference, payment_id)

    outcome = _settle(
        session,
        provider_name=provider.name,
        event_id=event_id,
        payment_id=payment_id,
        confirmation=confirmation,
        refund=refund,
    )
    if outcome is not None:
        return outcome

    if payment_id is None:  # pragma: no cover - guarded by _settle
        return WebhookOutcome(status="ignored", action="none")

    # The order was cancelled between the read and the locked write: refund,
    # then retry once with the same event id (the abort rolled the marker back).
    refund = _refund(provider, payment_reference, payment_id)
    retry = _settle(
        session,
        provider_name=provider.name,
        event_id=event_id,
        payment_id=payment_id,
        confirmation=confirmation,
        refund=refund,
    )
    if retry is None:  # pragma: no cover - the order cannot become pending again
        return WebhookOutcome(status="ignored", action="none")
    return retry
