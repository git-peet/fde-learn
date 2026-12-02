"""Settling provider payment webhooks exactly once.

Order of operations for one event:

1. verify the signature (no database),
2. read the payment and order, then end the read transaction,
3. call the provider ``confirm`` (and ``refund_payment`` for a late success)
   with no transaction open,
4. settle in one write transaction: processed-event marker, payment status,
   order status, cart conversion or cancellation, audit row; commit.

The marker insert is the replay gate. Because it happens inside the same
transaction as the effects, an event can never be marked without being applied
or applied without being marked.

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
from app.orders.models import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_PAID,
    ORDER_STATUS_PENDING,
    Order,
)
from app.payments.base import (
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
    order_id = payment.order_id if payment is not None else None
    order_status: str | None = None
    payment_status: str | None = None
    if payment is not None:
        payment_status = payment.status
    if order_id is not None:
        order = session.get(Order, order_id)
        if order is not None:
            order_status = order.status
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
        and order_status == ORDER_STATUS_CANCELLED
        and payment_status != "refunded"
        and confirmation.status is ConfirmationStatus.SUCCEEDED
    ):
        refund = provider.refund_payment(
            payment_reference=payment_reference,
            refund_request_id=refund_request_id_for(payment_id),
        )

    # Write phase: one transaction, marker first.
    now = get_datetime_utc()
    try:
        session.add(
            ProcessedWebhookEvent(provider=provider.name, provider_event_id=event_id)
        )
        session.flush()
    except IntegrityError:
        session.rollback()
        return WebhookOutcome(status="ignored", action="none")

    action = "none"
    payment = session.get(Payment, payment_id) if payment_id else None
    order = session.get(Order, order_id) if order_id else None

    if payment is not None and order is not None:
        if (
            confirmation.status is ConfirmationStatus.SUCCEEDED
            and order.status == ORDER_STATUS_PENDING
        ):
            payment.status = "succeeded"
            payment.updated_at = now
            order.status = ORDER_STATUS_PAID
            order.updated_at = now
            session.add(payment)
            session.add(order)
            _convert_cart(session, order.user_id, now)
            action = "paid"
        elif (
            confirmation.status is ConfirmationStatus.FAILED
            and order.status == ORDER_STATUS_PENDING
        ):
            payment.status = "failed"
            payment.updated_at = now
            session.add(payment)
            apply_cancellation(session, order, now=now)
            action = "cancelled"
        elif (
            confirmation.status is ConfirmationStatus.SUCCEEDED
            and order.status == ORDER_STATUS_CANCELLED
            and payment.status != "refunded"
            and refund is not None
        ):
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
            action = "refunded"

    session.commit()
    return WebhookOutcome(status="processed", action=action)
