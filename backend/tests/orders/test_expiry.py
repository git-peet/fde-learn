"""Tests for expiring pending orders and releasing their reservations (P3.4)."""

import json
import subprocess
import sys
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.audit.models import AuditLog
from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.core.db import engine
from app.main import app
from app.orders.expiry import PENDING_ORDER_TTL, expire_pending_orders
from app.orders.models import Order, OrderItem
from app.payments.mock import MOCK_WEBHOOK_SECRET, SUCCESSFUL_TEST_CARD
from app.payments.models import Payment, ProcessedWebhookEvent
from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER, sign_payload
from app.shop.models import Address, Cart, CartItem, Coupon

API = settings.API_V1_STR
WEBHOOK_URL = f"{API}/webhooks/payments"
BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Expiry tests", slug=f"expiry-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Expiry beans",
        slug=f"expiry-beans-{suffix}",
        description="Product for expiry tests.",
        price_cents=1890,
        stock_qty=5,
        category_id=category.id,
    )
    coupon = Coupon(
        code=f"EXPIRY{suffix}".upper(),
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
    coupon_code: str | None = None,
) -> dict[str, Any]:
    added = client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": 1},
    )
    assert added.status_code == 200, added.text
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
        json={"address_id": address.json()["id"], "payment_method": SUCCESSFUL_TEST_CARD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def backdate(db: Session, order_id: str, minutes: int = 20) -> None:
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.created_at = datetime.now(UTC) - timedelta(minutes=minutes)
    db.add(order)
    db.commit()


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


def used_count(db: Session, coupon_id: uuid.UUID) -> int:
    db.expire_all()
    coupon = db.get(Coupon, coupon_id)
    assert coupon is not None
    return coupon.used_count


def movements(db: Session, product_id: uuid.UUID) -> list[StockMovement]:
    db.expire_all()
    return list(
        db.exec(
            select(StockMovement)
            .where(col(StockMovement.product_id) == product_id)
            .order_by(col(StockMovement.created_at))
        ).all()
    )


def audit_actions(db: Session) -> list[str]:
    db.expire_all()
    # Physical row order is not insertion order once other tests free slots.
    rows = db.exec(select(AuditLog).order_by(col(AuditLog.created_at))).all()
    return [row.action for row in rows]


def open_cart(db: Session, email: str) -> Cart | None:
    db.expire_all()
    user = db.exec(
        select(Order.user_id).limit(1)
    ).first()
    if user is None:  # pragma: no cover - fixture always creates an order
        return None
    return db.exec(
        select(Cart).where(
            col(Cart.user_id) == user, col(Cart.status) == "open"
        )
    ).first()


def signed_body(reference: str, event_id: str | None = None) -> tuple[bytes, str]:
    body = json.dumps(
        {
            "event_id": event_id or f"evt_{uuid.uuid4().hex}",
            "payment_reference": reference,
        }
    ).encode()
    return body, sign_payload(MOCK_WEBHOOK_SECRET, body)


def test_expired_order_is_released_exactly_once(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product, coupon = shop["product"], shop["coupon"]
    placed = place_order(
        client, superuser_token_headers, product.id, coupon_code=coupon.code
    )
    assert stock_of(db, product.id) == 4
    assert used_count(db, coupon.id) == 1
    backdate(db, placed["order"]["id"])

    report = expire_pending_orders(db)

    assert report.examined == 1
    assert report.expired == 1
    assert order_status(db, placed["order"]["id"]) == "cancelled"
    assert stock_of(db, product.id) == 5
    assert used_count(db, coupon.id) == 0
    assert [row.delta for row in movements(db, product.id)] == [-1, 1]
    assert movements(db, product.id)[-1].reason == "order_cancelled"
    assert audit_actions(db) == ["order_created", "order_expired"]


def test_a_recent_order_is_left_alone(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    report = expire_pending_orders(db)

    assert report.examined == 0
    assert report.expired == 0
    assert order_status(db, placed["order"]["id"]) == "pending"
    assert stock_of(db, shop["product"].id) == 4


def test_a_repeat_run_is_harmless(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["product"]
    placed = place_order(client, superuser_token_headers, product.id)
    backdate(db, placed["order"]["id"])

    first = expire_pending_orders(db)
    second = expire_pending_orders(db)

    assert first.expired == 1
    assert second.examined == 0
    assert second.expired == 0
    assert stock_of(db, product.id) == 5
    assert len(movements(db, product.id)) == 2
    assert audit_actions(db) == ["order_created", "order_expired"]


def test_coupon_use_is_returned(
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
        coupon_code=coupon.code,
    )
    assert used_count(db, coupon.id) == 1
    backdate(db, placed["order"]["id"])

    expire_pending_orders(db)

    assert used_count(db, coupon.id) == 0


def test_the_cart_is_left_in_a_defined_state(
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
        coupon_code=coupon.code,
    )
    backdate(db, placed["order"]["id"])

    expire_pending_orders(db)

    db.expire_all()
    cart = db.exec(select(Cart).where(col(Cart.status) == "open")).one()
    assert cart.coupon_id == coupon.id
    items = db.exec(
        select(CartItem).where(col(CartItem.cart_id) == cart.id)
    ).all()
    assert len(items) == 1
    assert used_count(db, coupon.id) == 0
    assert db.exec(select(func.count()).select_from(Order)).one() == 1


def test_an_already_cancelled_order_is_skipped(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    backdate(db, placed["order"]["id"])
    expire_pending_orders(db)

    # Re-date it back into the candidate window; the status guard must skip it.
    backdate(db, placed["order"]["id"], minutes=30)
    report = expire_pending_orders(db)

    assert report.expired == 0
    assert stock_of(db, shop["product"].id) == 5
    assert len(movements(db, shop["product"].id)) == 2


@pytest.mark.parametrize("attempt", [0, 1])
def test_expiry_racing_the_webhook_never_mixes_state(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    attempt: int,
) -> None:
    product, coupon = shop["product"], shop["coupon"]
    placed = place_order(
        client, superuser_token_headers, product.id, coupon_code=coupon.code
    )
    backdate(db, placed["order"]["id"])
    body, signature = signed_body(placed["payment"]["reference"])

    def run_expiry() -> None:
        with Session(engine) as session:
            expire_pending_orders(session)

    def run_webhook() -> None:
        with TestClient(app) as thread_client:
            thread_client.post(
                WEBHOOK_URL,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    WEBHOOK_SIGNATURE_HEADER: signature,
                },
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [
            pool.submit(run_expiry),
            pool.submit(run_webhook),
        ]
        for future in outcomes:
            future.result()

    db.expire_all()
    order = db.get(Order, uuid.UUID(placed["order"]["id"]))
    payment = db.exec(select(Payment)).one()
    assert order is not None

    if order.status == "paid":
        assert payment.status == "succeeded"
        assert stock_of(db, product.id) == 4
        assert used_count(db, coupon.id) == 1
    else:
        assert order.status == "cancelled"
        assert payment.status == "refunded"
        assert stock_of(db, product.id) == 5
        assert used_count(db, coupon.id) == 0
        assert "late_payment_refunded" in audit_actions(db)


def test_the_command_runs_as_a_module(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    backdate(db, placed["order"]["id"])

    first = subprocess.run(
        [sys.executable, "-m", "app.orders.expiry"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    second = subprocess.run(
        [sys.executable, "-m", "app.orders.expiry"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert "expired=1" in first.stderr
    assert "expired=0" in second.stderr
    assert order_status(db, placed["order"]["id"]) == "cancelled"


def test_the_ttl_is_fifteen_minutes() -> None:
    assert PENDING_ORDER_TTL == timedelta(minutes=15)
