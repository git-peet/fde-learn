"""Tests for the mock payment provider's idempotency and card outcomes."""

import uuid

import pytest

from app.payments.base import (
    ConfirmationStatus,
    PaymentProviderError,
    PaymentStatus,
    RefundStatus,
    WebhookEvent,
)
from app.payments.mock import (
    FAILING_TEST_CARD,
    SUCCESSFUL_TEST_CARD,
    MockPaymentProvider,
)

AMOUNT = 4590


@pytest.fixture()
def provider() -> MockPaymentProvider:
    """Each test gets its own provider: the mock keeps state per instance."""
    return MockPaymentProvider()


def create(
    provider: MockPaymentProvider,
    order_id: uuid.UUID | None = None,
    amount_cents: int = AMOUNT,
    currency: str = "EUR",
    payment_method: str = SUCCESSFUL_TEST_CARD,
):
    return provider.create_payment(
        order_id=order_id or uuid.uuid4(),
        amount_cents=amount_cents,
        currency=currency,
        payment_method=payment_method,
    )


def event(reference: str, event_id: str | None = None) -> WebhookEvent:
    return WebhookEvent(
        provider="mock", event_id=event_id or f"evt_{uuid.uuid4().hex}", payment_reference=reference
    )


def test_created_intent_is_pending_and_carries_the_amount(provider) -> None:
    order_id = uuid.uuid4()
    intent = create(provider, order_id)

    assert intent.reference == f"mockpay_{order_id}"
    assert intent.order_id == order_id
    assert intent.amount_cents == AMOUNT
    assert intent.currency == "EUR"
    assert intent.status is PaymentStatus.PENDING


def test_create_is_idempotent_per_order(provider) -> None:
    order_id = uuid.uuid4()

    first = create(provider, order_id)
    second = create(provider, order_id)

    assert first == second


def test_create_refuses_a_different_amount_for_the_same_order(provider) -> None:
    order_id = uuid.uuid4()
    create(provider, order_id, amount_cents=1000)

    with pytest.raises(PaymentProviderError):
        create(provider, order_id, amount_cents=2000)


@pytest.mark.parametrize("amount_cents", [0, -1])
def test_create_refuses_non_positive_amounts(provider, amount_cents) -> None:
    with pytest.raises(PaymentProviderError):
        create(provider, amount_cents=amount_cents)


def test_create_refuses_unsupported_currency(provider) -> None:
    with pytest.raises(PaymentProviderError):
        create(provider, currency="USD")


def test_create_refuses_an_empty_payment_method(provider) -> None:
    with pytest.raises(PaymentProviderError):
        create(provider, payment_method="")


def test_successful_card_confirms_as_succeeded(provider) -> None:
    intent = create(provider)

    result = provider.confirm(event=event(intent.reference))

    assert result.status is ConfirmationStatus.SUCCEEDED
    assert result.already_processed is False


def test_failing_card_confirms_as_failed(provider) -> None:
    intent = create(provider, payment_method=FAILING_TEST_CARD)

    result = provider.confirm(event=event(intent.reference))

    assert result.status is ConfirmationStatus.FAILED


def test_unknown_reference_confirms_as_unknown_payment(provider) -> None:
    result = provider.confirm(event=event("mockpay_does_not_exist"))

    assert result.status is ConfirmationStatus.UNKNOWN_PAYMENT


def test_confirm_is_idempotent_per_event_id(provider) -> None:
    intent = create(provider)
    first_event = event(intent.reference)

    first = provider.confirm(event=first_event)
    second = provider.confirm(event=first_event)

    assert first.already_processed is False
    assert second.already_processed is True
    assert second.status is first.status
    assert second.reference == first.reference


def test_distinct_events_for_one_payment_are_processed_separately(provider) -> None:
    intent = create(provider)

    first = provider.confirm(event=event(intent.reference))
    second = provider.confirm(event=event(intent.reference))

    assert first.event_id != second.event_id
    assert first.already_processed is False
    assert second.already_processed is False


def test_refund_is_idempotent_per_refund_request(provider) -> None:
    intent = create(provider)
    refund_request_id = uuid.uuid4()

    first = provider.refund_payment(
        payment_reference=intent.reference, refund_request_id=refund_request_id
    )
    second = provider.refund_payment(
        payment_reference=intent.reference, refund_request_id=refund_request_id
    )

    assert first.status is RefundStatus.SUCCEEDED
    assert first.refund_reference == f"mockrefund_{refund_request_id}"
    assert second == first


def test_a_second_refund_request_reports_already_refunded(provider) -> None:
    intent = create(provider)
    provider.refund_payment(
        payment_reference=intent.reference, refund_request_id=uuid.uuid4()
    )

    second = provider.refund_payment(
        payment_reference=intent.reference, refund_request_id=uuid.uuid4()
    )

    assert second.status is RefundStatus.ALREADY_REFUNDED
    assert second.refund_reference is None


def test_refund_of_an_unknown_payment_fails(provider) -> None:
    result = provider.refund_payment(
        payment_reference="mockpay_missing", refund_request_id=uuid.uuid4()
    )

    assert result.status is RefundStatus.UNKNOWN_PAYMENT


def test_refund_of_a_failed_payment_fails(provider) -> None:
    intent = create(provider, payment_method=FAILING_TEST_CARD)

    result = provider.refund_payment(
        payment_reference=intent.reference, refund_request_id=uuid.uuid4()
    )

    assert result.status is RefundStatus.FAILED


def test_provider_instances_do_not_share_state() -> None:
    first = MockPaymentProvider()
    second = MockPaymentProvider()
    intent = create(first)

    result = second.confirm(event=event(intent.reference))

    assert result.status is ConfirmationStatus.UNKNOWN_PAYMENT
