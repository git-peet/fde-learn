"""Every order transition publishes one event in its own transaction (P4.2)."""

import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.audit.models import AuditLog
from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.orders.expiry import PENDING_ORDER_TTL, expire_pending_orders
from app.orders.models import Order, OrderItem
from app.outbox.events import (
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_CREATED,
    OUTBOX_ORDER_PAID,
)
from app.outbox.models import OutboxEvent
from app.payments import get_payment_provider
from app.payments.base import PaymentProviderError
from app.payments.mock import MOCK_WEBHOOK_SECRET, SUCCESSFUL_TEST_CARD
from app.payments.models import Payment, ProcessedWebhookEvent
from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER, sign_payload
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR
CHECKOUT_URL = f"{API}/checkout"
WEBHOOK_URL = f"{API}/webhooks/payments"


class FailingProvider:
    """A provider whose create_payment always fails, so checkout cancels."""

    name = "mock"

    def create_payment(self, **kwargs: Any) -> Any:
        raise PaymentProviderError("declined by the test provider")

    def confirm(self, **kwargs: Any) -> Any:  # pragma: no cover - unused
        raise PaymentProviderError("not used")

    def refund_payment(self, **kwargs: Any) -> Any:  # pragma: no cover - unused
        raise PaymentProviderError("not used")


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Outbox tests", slug=f"outbox-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Outbox beans",
        slug=f"outbox-beans-{suffix}",
        description="Beans for outbox tests.",
        price_cents=1890,
        stock_qty=5,
        category_id=category.id,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    db.refresh(category)

    try:
        yield {"product": product, "category": category}
    finally:
        db.exec(delete(ProcessedWebhookEvent))
        db.exec(delete(Payment))
        db.exec(delete(OrderItem))
        db.exec(delete(Order))
        db.commit()
        db.exec(delete(OutboxEvent))
        db.exec(delete(AuditLog))
        db.commit()
        db.exec(
            delete(StockMovement).where(col(StockMovement.product_id) == product.id)
        )
        db.commit()
        db.exec(delete(CartItem))
        db.exec(delete(Cart))
        db.commit()
        db.exec(delete(Address))
        db.commit()
        db.exec(delete(Product).where(col(Product.id) == product.id))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.commit()


@pytest.fixture()
def failing_provider() -> Generator[None]:
    from app.main import app

    app.dependency_overrides[get_payment_provider] = lambda: FailingProvider()
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)


def place_order(
    client: TestClient, headers: dict[str, str], product_id: uuid.UUID
) -> dict[str, Any]:
    cart = client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": 1},
    )
    assert cart.status_code == 200, cart.text
    address = client.post(
        f"{API}/addresses",
        headers=headers,
        json={
            "full_name": "Sanne de Vries",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    assert address.status_code == 201, address.text
    response = client.post(
        CHECKOUT_URL,
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": SUCCESSFUL_TEST_CARD,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def send_webhook(client: TestClient, reference: str) -> Any:
    body = json.dumps(
        {"event_id": f"evt_{uuid.uuid4().hex}", "payment_reference": reference}
    ).encode()
    return client.post(
        WEBHOOK_URL,
        content=body,
        headers={
            "Content-Type": "application/json",
            WEBHOOK_SIGNATURE_HEADER: sign_payload(MOCK_WEBHOOK_SECRET, body),
        },
    )


def events_for(db: Session, order_id: str) -> list[OutboxEvent]:
    db.expire_all()
    return list(
        db.exec(
            select(OutboxEvent)
            .where(col(OutboxEvent.entity_id) == uuid.UUID(order_id))
            .order_by(col(OutboxEvent.sequence))
        ).all()
    )


def audit_actions(db: Session, order_id: str) -> list[str]:
    db.expire_all()
    rows = db.exec(
        select(AuditLog)
        .where(col(AuditLog.entity_id) == uuid.UUID(order_id))
        .order_by(col(AuditLog.created_at))
    ).all()
    return [row.action for row in rows]


def counts(db: Session) -> dict[str, int]:
    return {
        "orders": db.exec(select(func.count()).select_from(Order)).one(),
        "audit": db.exec(select(func.count()).select_from(AuditLog)).one(),
        "outbox": db.exec(select(func.count()).select_from(OutboxEvent)).one(),
    }


def stock_of(db: Session, product_id: uuid.UUID) -> int:
    db.expire_all()
    product = db.get(Product, product_id)
    assert product is not None
    return product.stock_qty


def test_checkout_publishes_order_created_with_an_audit_row(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]

    events = events_for(db, order_id)
    assert [event.event_type for event in events] == [OUTBOX_ORDER_CREATED]
    payload = events[0].payload
    assert payload is not None
    assert set(payload) == {
        "order_id",
        "status",
        "subtotal_cents",
        "discount_cents",
        "shipping_cents",
        "total_cents",
        "item_count",
    }
    assert payload["order_id"] == order_id
    assert payload["status"] == "pending"
    assert payload["item_count"] == 1

    assert audit_actions(db, order_id) == [OUTBOX_ORDER_CREATED]


def test_webhook_settlement_publishes_order_paid(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]

    response = send_webhook(client, placed["payment"]["reference"])
    assert response.status_code == 200, response.text
    assert response.json()["action"] == "paid"

    events = events_for(db, order_id)
    assert [event.event_type for event in events] == [
        OUTBOX_ORDER_CREATED,
        OUTBOX_ORDER_PAID,
    ]
    paid_payload = events[-1].payload
    assert paid_payload is not None
    assert set(paid_payload) == {
        "order_id",
        "payment_id",
        "amount_cents",
        "currency",
    }
    assert paid_payload["order_id"] == order_id
    assert paid_payload["amount_cents"] == placed["payment"]["amount_cents"]

    assert audit_actions(db, order_id) == [OUTBOX_ORDER_CREATED, OUTBOX_ORDER_PAID]


def test_payment_failure_publishes_one_cancellation_with_its_reason(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    failing_provider: None,
    shop: dict[str, Any],
) -> None:
    cart = client.post(
        f"{API}/cart/items",
        headers=superuser_token_headers,
        json={"product_id": str(shop["product"].id), "quantity": 1},
    )
    assert cart.status_code == 200, cart.text
    address = client.post(
        f"{API}/addresses",
        headers=superuser_token_headers,
        json={
            "full_name": "Sanne de Vries",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    assert address.status_code == 201, address.text

    response = client.post(
        CHECKOUT_URL,
        headers={**superuser_token_headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": SUCCESSFUL_TEST_CARD,
        },
    )
    assert response.status_code == 502, response.text

    order = db.exec(select(Order).order_by(col(Order.created_at).desc())).first()
    assert order is not None
    order_id = str(order.id)
    assert order.status == "cancelled"

    events = events_for(db, order_id)
    assert [event.event_type for event in events] == [
        OUTBOX_ORDER_CREATED,
        OUTBOX_ORDER_CANCELLED,
    ]
    payload = events[-1].payload
    assert payload is not None
    assert payload["reason"] == "payment_failure"
    assert payload["previous_status"] == "pending"
    assert audit_actions(db, order_id) == [
        OUTBOX_ORDER_CREATED,
        OUTBOX_ORDER_CANCELLED,
    ]


def test_expiry_publishes_one_cancellation_with_the_expiry_reason(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]

    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.created_at = datetime.now(UTC) - PENDING_ORDER_TTL - timedelta(minutes=1)
    db.add(order)
    db.commit()

    report = expire_pending_orders(db, now=datetime.now(UTC))
    assert report.expired == 1

    events = events_for(db, order_id)
    assert [event.event_type for event in events] == [
        OUTBOX_ORDER_CREATED,
        OUTBOX_ORDER_CANCELLED,
    ]
    payload = events[-1].payload
    assert payload is not None
    assert payload["reason"] == "expiry"
    # Expiry keeps its own, more detailed audit action.
    assert "order_expired" in audit_actions(db, order_id)


def test_cart_and_catalogue_activity_publishes_nothing(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    before = counts(db)

    added = client.post(
        f"{API}/cart/items",
        headers=superuser_token_headers,
        json={"product_id": str(shop["product"].id), "quantity": 1},
    )
    assert added.status_code == 200, added.text

    adjusted = client.post(
        f"{API}/admin/products/{shop['product'].id}/stock",
        headers=superuser_token_headers,
        json={"delta": 2, "reason": "manual_adjustment"},
    )
    assert adjusted.status_code == 201, adjusted.text

    after = counts(db)
    assert after == before


def test_an_event_writer_failure_rolls_back_the_whole_checkout(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.orders.checkout as checkout_module

    def explode(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("injected outbox failure")

    monkeypatch.setattr(checkout_module, "record_outbox_event", explode)

    cart = client.post(
        f"{API}/cart/items",
        headers=superuser_token_headers,
        json={"product_id": str(shop["product"].id), "quantity": 1},
    )
    assert cart.status_code == 200, cart.text
    address = client.post(
        f"{API}/addresses",
        headers=superuser_token_headers,
        json={
            "full_name": "Sanne de Vries",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    assert address.status_code == 201, address.text
    before = counts(db)
    stock_before = stock_of(db, shop["product"].id)

    with pytest.raises(RuntimeError, match="injected outbox failure"):
        client.post(
            CHECKOUT_URL,
            headers={**superuser_token_headers, "Idempotency-Key": uuid.uuid4().hex},
            json={
                "address_id": address.json()["id"],
                "payment_method": SUCCESSFUL_TEST_CARD,
            },
        )

    db.expire_all()
    assert counts(db) == before
    assert stock_of(db, shop["product"].id) == stock_before
    remaining = client.get(f"{API}/cart", headers=superuser_token_headers).json()
    assert [item["quantity"] for item in remaining["items"]] == [1]
