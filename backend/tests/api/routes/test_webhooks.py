"""Tests for the signed, replay-safe payment webhook (P3.3)."""

import json
import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.audit.models import AuditLog
from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.main import app
from app.orders.checkout import apply_cancellation
from app.orders.models import Order, OrderItem
from app.payments import get_payment_provider
from app.payments.base import (
    ConfirmationResult,
    ConfirmationStatus,
    PaymentProviderError,
    RefundResult,
    RefundStatus,
)
from app.payments.mock import (
    FAILING_TEST_CARD,
    MOCK_WEBHOOK_SECRET,
    SUCCESSFUL_TEST_CARD,
)
from app.payments.models import Payment, ProcessedWebhookEvent
from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER, sign_payload
from app.shop.models import Address, Cart, CartItem, Coupon

API = settings.API_V1_STR
WEBHOOK_URL = f"{API}/webhooks/payments"


class ScriptedProvider:
    """Returns a fixed confirmation sequence and counts refunds."""

    name = "mock"
    webhook_secret = MOCK_WEBHOOK_SECRET

    def __init__(self, outcomes: list[ConfirmationStatus]) -> None:
        self._outcomes = list(outcomes)
        self.refund_calls = 0

    def confirm(self, *, event: Any) -> ConfirmationResult:
        status = (
            self._outcomes.pop(0)
            if self._outcomes
            else ConfirmationStatus.SUCCEEDED
        )
        return ConfirmationResult(
            status=status,
            reference=event.payment_reference,
            event_id=event.event_id,
            already_processed=False,
        )

    def refund_payment(self, **kwargs: Any) -> RefundResult:
        self.refund_calls += 1
        return RefundResult(
            status=RefundStatus.SUCCEEDED,
            payment_reference=kwargs["payment_reference"],
            refund_reference="scripted-refund",
        )

    def create_payment(self, **kwargs: Any) -> Any:  # pragma: no cover - unused
        raise PaymentProviderError("not used by webhook tests")


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Webhook tests", slug=f"webhook-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Webhook beans",
        slug=f"webhook-beans-{suffix}",
        description="Product for webhook tests.",
        price_cents=1890,
        stock_qty=5,
        category_id=category.id,
    )
    coupon = Coupon(
        code=f"WEBHOOK{suffix}".upper(),
        discount_type="percent",
        percent_off=10,
        max_uses=5,
    )
    db.add_all([product, coupon])
    db.commit()
    db.refresh(product)
    db.refresh(coupon)

    try:
        yield {"product": product, "coupon": coupon, "category": category}
    finally:
        db.rollback()
        db.exec(delete(AuditLog))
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
        db.exec(delete(Coupon).where(col(Coupon.id) == coupon.id))
        db.commit()
        db.exec(delete(Product).where(col(Product.id) == product.id))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.commit()


def place_order(
    client: TestClient,
    headers: dict[str, str],
    product_id: uuid.UUID,
    *,
    quantity: int = 1,
    card: str = SUCCESSFUL_TEST_CARD,
    coupon_code: str | None = None,
) -> dict[str, Any]:
    cart = client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": quantity},
    )
    assert cart.status_code == 200, cart.text
    if coupon_code:
        applied = client.post(
            f"{API}/cart/coupon",
            headers=headers,
            json={"code": coupon_code},
        )
        assert applied.status_code == 200, applied.text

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
        f"{API}/checkout",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": card,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def send(
    client: TestClient,
    payload: dict[str, Any] | bytes,
    *,
    signature: str | None = None,
    secret: str = MOCK_WEBHOOK_SECRET,
) -> Any:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    value = signature if signature is not None else sign_payload(secret, body)
    headers[WEBHOOK_SIGNATURE_HEADER] = value
    return client.post(WEBHOOK_URL, content=body, headers=headers)


def event_payload(reference: str, event_id: str | None = None) -> dict[str, str]:
    return {
        "event_id": event_id or f"evt_{uuid.uuid4().hex}",
        "payment_reference": reference,
    }


def markers(db: Session) -> int:
    db.expire_all()
    return db.exec(select(func.count()).select_from(ProcessedWebhookEvent)).one()


def audit_rows(db: Session) -> list[AuditLog]:
    db.expire_all()
    return list(db.exec(select(AuditLog)).all())


def payment_status(db: Session, reference: str) -> str:
    db.expire_all()
    payment = db.exec(
        select(Payment).where(col(Payment.provider_reference) == reference)
    ).one()
    return payment.status


def order_status(db: Session, order_id: str) -> str:
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    return order.status


def stock_of(db: Session, product_id: uuid.UUID) -> int:
    db.expire_all()
    product = db.get(Product, product_id)
    assert product is not None
    return product.stock_qty


def open_cart(db: Session, user_id: uuid.UUID) -> Cart | None:
    db.expire_all()
    return db.exec(
        select(Cart).where(col(Cart.user_id) == user_id, col(Cart.status) == "open")
    ).first()


def test_bad_signature_is_rejected(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    response = send(
        client,
        event_payload(placed["payment"]["reference"]),
        signature="sha256=deadbeef",
    )

    assert response.status_code == 400
    assert markers(db) == 0
    assert order_status(db, placed["order"]["id"]) == "pending"


def test_missing_signature_is_rejected(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    body = json.dumps(event_payload(placed["payment"]["reference"])).encode()

    response = client.post(
        WEBHOOK_URL, content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert markers(db) == 0


def test_success_marks_paid_and_converts_the_cart(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    response = send(client, event_payload(placed["payment"]["reference"]))

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "processed", "action": "paid"}
    assert order_status(db, placed["order"]["id"]) == "paid"
    assert payment_status(db, placed["payment"]["reference"]) == "succeeded"
    assert markers(db) == 1

    cart = client.get(f"{API}/cart", headers=superuser_token_headers).json()
    assert cart["id"] is None
    assert cart["items"] == []


def test_replay_is_ignored(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    payload = event_payload(placed["payment"]["reference"])

    first = send(client, payload)
    second = send(client, payload)

    assert first.json() == {"status": "processed", "action": "paid"}
    assert second.status_code == 200
    assert second.json() == {"status": "ignored", "action": "none"}
    assert markers(db) == 1
    assert payment_status(db, placed["payment"]["reference"]) == "succeeded"
    assert stock_of(db, shop["product"].id) == 4


def test_distinct_events_for_one_payment_are_both_recorded(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    reference = placed["payment"]["reference"]

    first = send(client, event_payload(reference))
    second = send(client, event_payload(reference))

    assert first.json()["action"] == "paid"
    assert second.json() == {"status": "processed", "action": "none"}
    assert markers(db) == 2
    assert order_status(db, placed["order"]["id"]) == "paid"
    assert stock_of(db, shop["product"].id) == 4


def test_success_then_failure_cannot_cancel_a_paid_order(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    reference = placed["payment"]["reference"]

    # The scripted provider cannot create payments, so install it after checkout.
    provider = ScriptedProvider(
        [ConfirmationStatus.SUCCEEDED, ConfirmationStatus.FAILED]
    )
    app.dependency_overrides[get_payment_provider] = lambda: provider
    try:
        send(client, event_payload(reference))
        second = send(client, event_payload(reference))
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)

    assert second.json() == {"status": "processed", "action": "none"}
    assert order_status(db, placed["order"]["id"]) == "paid"
    assert stock_of(db, shop["product"].id) == 4
    movements = db.exec(
        select(StockMovement).where(
            col(StockMovement.product_id) == shop["product"].id
        )
    ).all()
    assert [row.delta for row in movements] == [-1]


def test_failure_on_a_pending_order_cancels_and_restocks(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    coupon = shop["coupon"]
    placed = place_order(
        client,
        superuser_token_headers,
        shop["product"].id,
        quantity=2,
        card=FAILING_TEST_CARD,
        coupon_code=coupon.code,
    )
    assert stock_of(db, shop["product"].id) == 3
    db.expire_all()
    assert db.get(Coupon, coupon.id).used_count == 1

    response = send(client, event_payload(placed["payment"]["reference"]))

    assert response.json() == {"status": "processed", "action": "cancelled"}
    assert order_status(db, placed["order"]["id"]) == "cancelled"
    assert payment_status(db, placed["payment"]["reference"]) == "failed"
    assert stock_of(db, shop["product"].id) == 5
    db.expire_all()
    assert db.get(Coupon, coupon.id).used_count == 0
    movements = db.exec(
        select(StockMovement)
        .where(col(StockMovement.product_id) == shop["product"].id)
        .order_by(col(StockMovement.created_at))
    ).all()
    assert [row.delta for row in movements] == [-2, 2]
    assert movements[-1].reason == "order_cancelled"


def test_late_success_after_cancellation_refunds_once(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    db.expire_all()
    before = [
        row.delta
        for row in db.exec(
            select(StockMovement).where(
                col(StockMovement.product_id) == shop["product"].id
            )
        ).all()
    ]
    assert before == [-1], before
    assert stock_of(db, shop["product"].id) == 4

    order = db.get(Order, uuid.UUID(placed["order"]["id"]))
    assert order is not None
    apply_cancellation(db, order, reason="payment_failure")
    db.commit()
    after = [
        row.delta
        for row in db.exec(
            select(StockMovement)
            .where(col(StockMovement.product_id) == shop["product"].id)
            .order_by(col(StockMovement.created_at))
        ).all()
    ]
    assert after == [-1, 1], after
    assert stock_of(db, shop["product"].id) == 5

    late_event = event_payload(placed["payment"]["reference"])
    response = send(client, late_event)

    assert response.json() == {"status": "processed", "action": "refunded"}
    assert order_status(db, placed["order"]["id"]) == "cancelled"
    assert payment_status(db, placed["payment"]["reference"]) == "refunded"
    assert stock_of(db, shop["product"].id) == 5
    # Checkout and the cancellation now add their own transition audit rows, so
    # this test looks only at the refund row it cares about.
    rows = [row for row in audit_rows(db) if row.action == "late_payment_refunded"]
    assert len(rows) == 1
    assert rows[0].action == "late_payment_refunded"
    assert rows[0].entity == "payment"
    assert rows[0].data is not None
    assert rows[0].data["refund_status"] == "succeeded"

    # Replaying the same event changes nothing.
    replay = send(client, late_event)
    assert replay.json() == {"status": "ignored", "action": "none"}

    # A different event id for the same payment also refunds nothing again.
    other = send(
        client,
        event_payload(placed["payment"]["reference"], event_id="evt_other"),
    )
    assert other.json() == {"status": "processed", "action": "none"}
    refund_rows = [
        row for row in audit_rows(db) if row.action == "late_payment_refunded"
    ]
    assert len(refund_rows) == 1


def test_unknown_reference_is_ignored_with_a_marker(
    client: TestClient, db: Session, shop: dict[str, Any]
) -> None:
    response = send(client, event_payload("mockpay_does_not_exist"))

    assert response.status_code == 200
    assert response.json() == {"status": "processed", "action": "none"}
    assert markers(db) == 1


def test_malformed_body_is_rejected(
    client: TestClient, db: Session, shop: dict[str, Any]
) -> None:
    response = send(client, b"{not json")

    assert response.status_code == 422
    assert markers(db) == 0


def test_missing_fields_are_rejected(
    client: TestClient, db: Session, shop: dict[str, Any]
) -> None:
    response = send(client, {"event_id": "evt_1"})

    assert response.status_code == 422
    assert markers(db) == 0
