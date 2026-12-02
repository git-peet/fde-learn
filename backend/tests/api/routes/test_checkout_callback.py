"""Tests for the mock provider's post-commit self-callback (P3.6)."""

import logging
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.main import app
from app.orders.expiry import expire_pending_orders
from app.orders.models import Order, OrderItem
from app.payments import get_payment_provider
from app.payments.callbacks import WebhookTransport
from app.payments.mock import (
    FAILING_TEST_CARD,
    SUCCESSFUL_TEST_CARD,
    MockPaymentProvider,
)
from app.payments.models import Payment, ProcessedWebhookEvent
from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR
CALLBACK_URL = "http://testserver/api/v1/webhooks/payments"


class ForwardingTransport:
    """Delivers the callback into the app with a nested client, like a provider."""

    def __init__(self) -> None:
        self.deliveries: list[bytes] = []
        self.signatures: list[str] = []

    def post(self, url: str, body: bytes, signature: str) -> bool:
        self.deliveries.append(body)
        self.signatures.append(signature)
        with TestClient(app) as nested:
            response = nested.post(
                url.replace("http://testserver", ""),
                content=body,
                headers={
                    "Content-Type": "application/json",
                    WEBHOOK_SIGNATURE_HEADER: signature,
                },
            )
        return 200 <= response.status_code < 300


class FailingTransport:
    def __init__(self) -> None:
        self.attempts = 0

    def post(self, url: str, body: bytes, signature: str) -> bool:
        self.attempts += 1
        return False


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Callback tests", slug=f"callback-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Callback beans",
        slug=f"callback-beans-{suffix}",
        description="Product for callback tests.",
        price_cents=1890,
        stock_qty=5,
        category_id=category.id,
    )
    db.add(product)
    db.commit()
    db.refresh(product)

    try:
        yield {"product": product, "category": category}
    finally:
        db.rollback()
        db.exec(delete(ProcessedWebhookEvent))
        db.exec(delete(Payment))
        db.exec(delete(OrderItem))
        db.exec(delete(Order))
        db.commit()
        db.exec(
            delete(StockMovement).where(
                col(StockMovement.product_id) == product.id
            )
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
def provider_with(monkeypatch: pytest.MonkeyPatch) -> Generator[Any]:
    """Install a mock provider whose transport the test controls."""

    def install(transport: WebhookTransport) -> MockPaymentProvider:
        provider = MockPaymentProvider(
            transport=transport, callback_url=CALLBACK_URL
        )
        app.dependency_overrides[get_payment_provider] = lambda: provider
        return provider

    try:
        yield install
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)


def place_order(
    client: TestClient,
    headers: dict[str, str],
    product_id: uuid.UUID,
    *,
    card: str = SUCCESSFUL_TEST_CARD,
) -> Any:
    added = client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": 1},
    )
    assert added.status_code == 200, added.text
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
    return client.post(
        f"{API}/checkout",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={"address_id": address.json()["id"], "payment_method": card},
    )


def order_status(db: Session, order_id: str) -> str:
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    return order.status


def marker_count(db: Session) -> int:
    db.expire_all()
    return db.exec(select(func.count()).select_from(ProcessedWebhookEvent)).one()


def stock_of(db: Session, product_id: uuid.UUID) -> int:
    db.expire_all()
    product = db.get(Product, product_id)
    assert product is not None
    return product.stock_qty


def test_the_success_card_settles_to_paid_without_a_manual_step(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    provider_with: Any,
) -> None:
    transport = ForwardingTransport()
    provider_with(transport)

    response = place_order(client, superuser_token_headers, shop["product"].id)

    assert response.status_code == 201, response.text
    assert len(transport.deliveries) == 1
    assert order_status(db, response.json()["order"]["id"]) == "paid"
    db.expire_all()
    payment = db.exec(select(Payment)).one()
    assert payment.status == "succeeded"
    assert marker_count(db) == 1
    cart = client.get(f"{API}/cart", headers=superuser_token_headers).json()
    assert cart["id"] is None


def test_the_failing_card_is_pending_then_cancelled(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    provider_with: Any,
) -> None:
    transport = ForwardingTransport()
    provider_with(transport)

    response = place_order(
        client,
        superuser_token_headers,
        shop["product"].id,
        card=FAILING_TEST_CARD,
    )

    assert response.status_code == 201, response.text
    assert len(transport.deliveries) == 1
    assert order_status(db, response.json()["order"]["id"]) == "cancelled"
    db.expire_all()
    assert db.exec(select(Payment)).one().status == "failed"
    assert stock_of(db, shop["product"].id) == 5


def test_a_failed_delivery_leaves_the_order_pending_and_logs(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    provider_with: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = FailingTransport()
    provider_with(transport)

    with caplog.at_level(logging.WARNING, logger="app.payments.mock"):
        response = place_order(client, superuser_token_headers, shop["product"].id)

    assert response.status_code == 201, response.text
    assert transport.attempts == 1
    order_id = response.json()["order"]["id"]
    assert order_status(db, order_id) == "pending"
    assert marker_count(db) == 0
    assert any(
        response.json()["payment"]["reference"] in record.getMessage()
        for record in caplog.records
    )
    assert all(
        "sha256=" not in record.getMessage() for record in caplog.records
    )

    # The expiry worker is what reclaims a pending order after a dead callback.
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.created_at = datetime.now(UTC) - timedelta(minutes=30)
    db.add(order)
    db.commit()

    report = expire_pending_orders(db)

    assert report.expired == 1
    assert order_status(db, order_id) == "cancelled"
    assert stock_of(db, shop["product"].id) == 5


def test_a_duplicate_delivery_settles_once(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    provider_with: Any,
) -> None:
    transport = ForwardingTransport()
    provider_with(transport)
    response = place_order(client, superuser_token_headers, shop["product"].id)
    assert response.status_code == 201
    body = transport.deliveries[0]
    signature = transport.signatures[0]

    duplicate = client.post(
        f"{API}/webhooks/payments",
        content=body,
        headers={
            "Content-Type": "application/json",
            WEBHOOK_SIGNATURE_HEADER: signature,
        },
    )

    assert duplicate.status_code == 200
    assert duplicate.json() == {"status": "ignored", "action": "none"}
    assert marker_count(db) == 1
    assert order_status(db, response.json()["order"]["id"]) == "paid"
    assert stock_of(db, shop["product"].id) == 4
