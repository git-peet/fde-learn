"""The payment-provider contract: three operations, typed results, no database.

This module must stay free of database and ORM imports (see the package
docstring). Everything a caller needs to talk to a provider lives here.
"""

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class PaymentStatus(StrEnum):
    """Payment lifecycle; the values match the ``payment.status`` CHECK."""

    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUNDED = "refunded"


class ConfirmationStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN_PAYMENT = "unknown_payment"


class RefundStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    ALREADY_REFUNDED = "already_refunded"
    UNKNOWN_PAYMENT = "unknown_payment"


class PaymentProviderError(ValueError):
    """Raised when a provider call is refused before any side effect."""


@dataclass(frozen=True)
class PaymentIntent:
    """What the provider knows about a payment right after creation."""

    reference: str
    order_id: uuid.UUID
    amount_cents: int
    currency: str
    status: PaymentStatus


@dataclass(frozen=True)
class WebhookEvent:
    """What a provider sends back to confirm a payment."""

    provider: str
    event_id: str
    payment_reference: str


@dataclass(frozen=True)
class ConfirmationResult:
    """Outcome of confirming one provider event.

    ``already_processed`` is True when the same event id was seen before, so the
    caller knows the effect happened exactly once.
    """

    status: ConfirmationStatus
    reference: str
    event_id: str
    already_processed: bool


@dataclass(frozen=True)
class RefundResult:
    status: RefundStatus
    payment_reference: str
    refund_reference: str | None = None


class PaymentProvider(Protocol):
    """The boundary checkout, webhooks and refunds code against."""

    name: str

    def create_payment(
        self,
        *,
        order_id: uuid.UUID,
        amount_cents: int,
        currency: str,
        payment_method: str,
    ) -> PaymentIntent: ...

    def confirm(self, *, event: WebhookEvent) -> ConfirmationResult: ...

    def refund_payment(
        self, *, payment_reference: str, refund_request_id: uuid.UUID
    ) -> RefundResult: ...
