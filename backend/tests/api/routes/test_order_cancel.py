"""Customer self-service cancellation of a pending order (P4.3)."""

import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, select

from app.audit.models import AuditLog
from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.orders.models import Order, OrderItem
from app.outbox.models import OutboxEvent
from app.payments.mock import SUCCESSFUL_TEST_CARD
from app.payments.models import Payment
from app.shop.models import Address, Cart, CartItem, Coupon

API = settings.API_V1_STR


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Cancel tests", slug=f"cancel-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Cancel beans",
        slug=f"cancel-beans-{suffix}",
        description="Product for cancellation tests.",
        price_cents=1890,
        stock_qty=5,
        category_id=category.id,
    )
    coupon = Coupon(
        code=f"CANCEL{suffix}".upper(),
        discount_type="percent",
        percent_off=25,
        max_uses=10,
    )
    db.add_all([product, coupon])
    db.commit()
    db.refresh(product)
    db.refresh(coupon)

    try:
        yield {"product": product, "coupon": coupon, "category": category}
    finally:
        db.rollback()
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
            f"{API}/cart/coupon", headers=headers, json={"code": coupon_code}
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
            "payment_method": SUCCESSFUL_TEST_CARD,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def movements(db: Session, product_id: uuid.UUID) -> list[StockMovement]:
    db.expire_all()
    return list(
        db.exec(
            select(StockMovement)
            .where(col(StockMovement.product_id) == product_id)
            .order_by(col(StockMovement.created_at))
        ).all()
    )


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


def events_for(db: Session, order_id: str) -> list[OutboxEvent]:
    db.expire_all()
    return list(
        db.exec(
            select(OutboxEvent)
            .where(col(OutboxEvent.entity_id) == uuid.UUID(order_id))
            .order_by(col(OutboxEvent.sequence))
        ).all()
    )


def audits_for(db: Session, order_id: str) -> list[AuditLog]:
    db.expire_all()
    return list(
        db.exec(
            select(AuditLog)
            .where(col(AuditLog.entity_id) == uuid.UUID(order_id))
            .order_by(col(AuditLog.created_at))
        ).all()
    )


def set_status(db: Session, order_id: str, status: str) -> None:
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = status
    db.add(order)
    db.commit()


def test_cancelling_a_pending_order_restocks_and_reports(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(
        client,
        superuser_token_headers,
        shop["product"].id,
        coupon_code=shop["coupon"].code,
    )
    order_id = placed["order"]["id"]
    assert stock_of(db, shop["product"].id) == 4
    assert used_count(db, shop["coupon"].id) == 1

    response = client.post(
        f"{API}/orders/{order_id}/cancel", headers=superuser_token_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "cancelled"
    assert [entry["event_type"] for entry in body["timeline"]] == [
        "order_created",
        "order_cancelled",
    ]

    assert stock_of(db, shop["product"].id) == 5
    assert used_count(db, shop["coupon"].id) == 0
    assert [row.delta for row in movements(db, shop["product"].id)] == [-1, 1]
    assert movements(db, shop["product"].id)[-1].reason == "order_cancelled"

    audits = audits_for(db, order_id)
    assert [row.action for row in audits] == ["order_created", "order_cancelled"]
    assert audits[-1].actor_user_id is not None
    assert audits[-1].data is not None
    assert audits[-1].data["reason"] == "customer"

    events = events_for(db, order_id)
    assert [event.event_type for event in events] == [
        "order_created",
        "order_cancelled",
    ]
    cancelled = events[-1].payload
    assert cancelled is not None
    assert cancelled["reason"] == "customer"
    assert cancelled["previous_status"] == "pending"
    assert cancelled["coupon_released"] is True


def test_cancelling_twice_is_a_conflict_and_changes_nothing(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    first = client.post(
        f"{API}/orders/{order_id}/cancel", headers=superuser_token_headers
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"{API}/orders/{order_id}/cancel", headers=superuser_token_headers
    )
    assert second.status_code == 409, second.text
    assert "cancelled" in second.json()["detail"].lower()

    assert stock_of(db, shop["product"].id) == 5
    assert [row.delta for row in movements(db, shop["product"].id)] == [-1, 1]
    assert [event.event_type for event in events_for(db, order_id)] == [
        "order_created",
        "order_cancelled",
    ]


@pytest.mark.parametrize("status", ["paid", "shipped"])
def test_a_settled_order_cannot_be_cancelled_by_the_customer(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    status: str,
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, status)

    response = client.post(
        f"{API}/orders/{order_id}/cancel", headers=superuser_token_headers
    )
    assert response.status_code == 409, response.text

    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == status
    assert [row.delta for row in movements(db, shop["product"].id)] == [-1]
    assert [event.event_type for event in events_for(db, order_id)] == [
        "order_created"
    ]


def test_another_user_cannot_cancel_my_order(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]

    response = client.post(
        f"{API}/orders/{order_id}/cancel", headers=normal_user_token_headers
    )

    assert response.status_code == 404, response.text
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "pending"


def test_cancelling_requires_authentication(
    client: TestClient, shop: dict[str, Any]
) -> None:
    assert client.post(f"{API}/orders/{uuid.uuid4()}/cancel").status_code == 401


def test_two_parallel_cancels_restock_once(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]

    def cancel(_: int) -> int:
        return client.post(
            f"{API}/orders/{order_id}/cancel", headers=superuser_token_headers
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(cancel, range(2)))

    assert codes == [200, 409]
    assert stock_of(db, shop["product"].id) == 5
    assert [row.delta for row in movements(db, shop["product"].id)] == [-1, 1]
    assert [event.event_type for event in events_for(db, order_id)] == [
        "order_created",
        "order_cancelled",
    ]
