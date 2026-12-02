"""Database-level tests for the payment tables (P3.1)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete

from app.core.db import engine
from app.payments.models import Payment, ProcessedWebhookEvent


@pytest.fixture(autouse=True)
def clean_payment_tables(db: Session) -> Generator[None]:
    try:
        yield
    finally:
        db.exec(delete(ProcessedWebhookEvent))
        db.exec(delete(Payment))
        db.commit()


def make_payment(db: Session, **overrides: Any) -> Payment:
    values: dict[str, Any] = {
        "order_id": uuid.uuid4(),
        "provider": "mock",
        "provider_reference": f"mockpay_{uuid.uuid4().hex}",
        "status": "pending",
        "amount_cents": 4590,
        "currency": "EUR",
    }
    values.update(overrides)
    payment = Payment(**values)
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


def test_payment_tables_and_columns_exist() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"payment", "processed_webhook_event"} <= tables

    columns = {column["name"] for column in inspector.get_columns("payment")}
    assert columns == {
        "id",
        "order_id",
        "provider",
        "provider_reference",
        "status",
        "amount_cents",
        "currency",
        "created_at",
        "updated_at",
    }

    event_columns = {
        column["name"]
        for column in inspector.get_columns("processed_webhook_event")
    }
    assert event_columns == {"id", "provider", "provider_event_id", "received_at"}


def test_payment_has_no_foreign_key_yet() -> None:
    """The order FK is deferred to P3.2, which creates the order table."""

    assert inspect(engine).get_foreign_keys("payment") == []


def test_payment_check_constraints() -> None:
    inspector = inspect(engine)
    checks = {check["name"] for check in inspector.get_check_constraints("payment")}

    assert {
        "ck_payment_status",
        "ck_payment_amount_positive",
        "ck_payment_currency_eur",
    } <= checks


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "unknown"},
        {"amount_cents": 0},
        {"amount_cents": -100},
        {"currency": "USD"},
    ],
)
def test_payment_check_constraints_reject_bad_rows(
    db: Session, overrides: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        make_payment(db, **overrides)
    db.rollback()


def test_provider_reference_is_unique(db: Session) -> None:
    reference = f"mockpay_{uuid.uuid4().hex}"
    make_payment(db, provider_reference=reference)

    with pytest.raises(IntegrityError):
        make_payment(db, provider_reference=reference)
    db.rollback()


def test_only_one_payment_per_order(db: Session) -> None:
    order_id = uuid.uuid4()
    make_payment(db, order_id=order_id)

    with pytest.raises(IntegrityError):
        make_payment(db, order_id=order_id)
    db.rollback()


def test_processed_webhook_event_is_unique_per_provider_and_event(
    db: Session,
) -> None:
    db.add(ProcessedWebhookEvent(provider="mock", provider_event_id="evt_1"))
    db.commit()

    db.add(ProcessedWebhookEvent(provider="mock", provider_event_id="evt_1"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(ProcessedWebhookEvent(provider="other", provider_event_id="evt_1"))
    db.commit()
    assert (
        db.exec(
            delete(ProcessedWebhookEvent).where(
                ProcessedWebhookEvent.provider == "other"
            )
        )
        is not None
    )
    db.commit()


def test_payment_timestamps_are_timezone_aware(db: Session) -> None:
    payment = make_payment(db)

    assert payment.created_at.tzinfo is not None
    assert payment.updated_at.tzinfo is not None
