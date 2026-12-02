"""Deterministic in-process mock provider.

All three operations are idempotent:

- ``create_payment`` is keyed by the order id (the provider idempotency key), so
  a retry after a crash returns the same reference instead of charging twice. A
  repeat call with a different amount or currency is refused.
- ``confirm`` is keyed by the provider event id, so a replayed webhook reports
  the stored result with ``already_processed=True``.
- ``refund_payment`` is keyed by the refund-request id and refunds a payment at
  most once, because only full refunds exist.

The mock keeps its state in per-instance dictionaries: tests build their own
provider, and nothing leaks between tests. This module never touches a database
(see the package docstring).
"""

import uuid
from dataclasses import dataclass, replace

from app.payments.base import (
    ConfirmationResult,
    ConfirmationStatus,
    PaymentIntent,
    PaymentProviderError,
    PaymentStatus,
    RefundResult,
    RefundStatus,
    WebhookEvent,
)

SUCCESSFUL_TEST_CARD = "4242424242424242"
FAILING_TEST_CARD = "4000000000000002"
SUPPORTED_CURRENCY = "EUR"

# Public mock value used to sign webhook bodies. It is not a credential: a real
# provider would read its signing secret from settings.
MOCK_WEBHOOK_SECRET = "mock-webhook-secret-not-a-credential"


@dataclass(frozen=True)
class _StoredPayment:
    reference: str
    order_id: uuid.UUID
    amount_cents: int
    currency: str
    fails: bool


class MockPaymentProvider:
    """A deterministic stand-in for a real payment provider."""

    name = "mock"
    webhook_secret = MOCK_WEBHOOK_SECRET

    def __init__(self) -> None:
        self._payments: dict[str, _StoredPayment] = {}
        self._events: dict[str, ConfirmationResult] = {}
        self._refunds: dict[uuid.UUID, RefundResult] = {}
        self._refunded: set[str] = set()

    def create_payment(
        self,
        *,
        order_id: uuid.UUID,
        amount_cents: int,
        currency: str,
        payment_method: str,
    ) -> PaymentIntent:
        if amount_cents <= 0:
            raise PaymentProviderError("amount_cents must be positive")
        if currency != SUPPORTED_CURRENCY:
            raise PaymentProviderError(
                f"unsupported currency {currency!r}; only "
                f"{SUPPORTED_CURRENCY} is accepted"
            )
        if not payment_method:
            raise PaymentProviderError("payment_method is required")

        reference = f"mockpay_{order_id}"
        existing = self._payments.get(reference)
        if existing is not None:
            if existing.amount_cents != amount_cents or existing.currency != currency:
                raise PaymentProviderError(
                    "this order already has a payment with a different amount "
                    "or currency"
                )
            return self._intent(existing)

        payment = _StoredPayment(
            reference=reference,
            order_id=order_id,
            amount_cents=amount_cents,
            currency=currency,
            fails=payment_method == FAILING_TEST_CARD,
        )
        self._payments[reference] = payment
        return self._intent(payment)

    def confirm(self, *, event: WebhookEvent) -> ConfirmationResult:
        stored = self._events.get(event.event_id)
        if stored is not None:
            return replace(stored, already_processed=True)

        payment = self._payments.get(event.payment_reference)
        if payment is None:
            result = ConfirmationResult(
                status=ConfirmationStatus.UNKNOWN_PAYMENT,
                reference=event.payment_reference,
                event_id=event.event_id,
                already_processed=False,
            )
        else:
            result = ConfirmationResult(
                status=(
                    ConfirmationStatus.FAILED
                    if payment.fails
                    else ConfirmationStatus.SUCCEEDED
                ),
                reference=payment.reference,
                event_id=event.event_id,
                already_processed=False,
            )

        self._events[event.event_id] = result
        return result

    def refund_payment(
        self, *, payment_reference: str, refund_request_id: uuid.UUID
    ) -> RefundResult:
        stored_refund = self._refunds.get(refund_request_id)
        if stored_refund is not None:
            return stored_refund

        payment = self._payments.get(payment_reference)
        if payment is None:
            result = RefundResult(
                status=RefundStatus.UNKNOWN_PAYMENT,
                payment_reference=payment_reference,
            )
        elif payment.fails:
            result = RefundResult(
                status=RefundStatus.FAILED,
                payment_reference=payment_reference,
            )
        elif payment_reference in self._refunded:
            result = RefundResult(
                status=RefundStatus.ALREADY_REFUNDED,
                payment_reference=payment_reference,
            )
        else:
            self._refunded.add(payment_reference)
            result = RefundResult(
                status=RefundStatus.SUCCEEDED,
                payment_reference=payment_reference,
                refund_reference=f"mockrefund_{refund_request_id}",
            )

        self._refunds[refund_request_id] = result
        return result

    @staticmethod
    def _intent(payment: _StoredPayment) -> PaymentIntent:
        return PaymentIntent(
            reference=payment.reference,
            order_id=payment.order_id,
            amount_cents=payment.amount_cents,
            currency=payment.currency,
            status=PaymentStatus.PENDING,
        )
