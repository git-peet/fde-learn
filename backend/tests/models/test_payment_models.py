"""Database-level tests for the payment tables (P3.1, updated in P3.2)."""

import uuid
from collections.abc import Callable, Generator
from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete

from app.core.db import engine
from app.models import User
from app.orders.models import Order
from app.payments.models import Payment, ProcessedWebhookEvent


@pytest.fixture(autouse=True)
def clean_payment_tables(db: Session) -> Generator[None]:
    try:
        yield
    finally:
        db.rollback()
        db.exec(delete(ProcessedWebhookEvent))
        db.exec(delete(Payment))
        db.exec(delete(Order))
        db.exec(delete(User).where(col(User.email).like("payment-tests-%")))
        db.commit()


@pytest.fixture()
def order_factory(db: Session) -> Callable[[], Order]:
    """Payments reference an order now that the P3.2 foreign key exists."""

    def make() -> Order:
        suffix = uuid.uuid4().hex[:8]
        user = User(
            email=f"payment-tests-{suffix}@example.com", hashed_password="x"
        )
        db.add(user)
        db.flush()
        order = Order(
            user_id=user.id,
            status="pending",
            subtotal_cents=4590,
            discount_cents=0,
            shipping_cents=0,
            total_cents=4590,
            shipping_full_name="Test Person",
            shipping_line1="Keizersgracht 1",
            shipping_city="Amsterdam",
            shipping_postal_code="1015 CJ",
            shipping_country="NL",
            idempotency_key=f"key-{suffix}",
        )
        db.add(order)
        db.commit()
        db.refresh(order)
        return order

    return make


def make_payment(db: Session, order: Order, **overrides: Any) -> Payment:
    values: dict[str, Any] = {
        "order_id": order.id,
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


def test_payment_references_an_order() -> None:
    """P3.2 added the foreign key that P3.1 deferred."""

    foreign_keys = inspect(engine).get_foreign_keys("payment")

    assert any(
        fk["referred_table"] == "order"
        and fk["constrained_columns"] == ["order_id"]
        and (fk.get("options") or {}).get("ondelete") == "RESTRICT"
        for fk in foreign_keys
    )


def test_payment_check_constraints() -> None:
    inspector = inspect(engine)
    checks = {
        check["name"] for check in inspector.get_check_constraints("payment")
    }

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
    db: Session,
    order_factory: Callable[[], Order],
    overrides: dict[str, Any],
) -> None:
    with pytest.raises(IntegrityError):
        make_payment(db, order_factory(), **overrides)
    db.rollback()


def test_provider_reference_is_unique(
    db: Session, order_factory: Callable[[], Order]
) -> None:
    reference = f"mockpay_{uuid.uuid4().hex}"
    make_payment(db, order_factory(), provider_reference=reference)

    with pytest.raises(IntegrityError):
        make_payment(db, order_factory(), provider_reference=reference)
    db.rollback()


def test_only_one_payment_per_order(
    db: Session, order_factory: Callable[[], Order]
) -> None:
    order = order_factory()
    make_payment(db, order)

    with pytest.raises(IntegrityError):
        make_payment(db, order)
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


def test_payment_timestamps_are_timezone_aware(
    db: Session, order_factory: Callable[[], Order]
) -> None:
    payment = make_payment(db, order_factory())

    assert payment.created_at.tzinfo is not None
    assert payment.updated_at.tzinfo is not None
