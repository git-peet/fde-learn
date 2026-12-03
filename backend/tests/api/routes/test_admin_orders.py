"""Superuser-only admin fulfilment: list, ship, deliver and cancel (P4.4)."""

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
ADMIN_ORDERS = f"{API}/admin/orders"


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Admin order tests", slug=f"admin-order-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Admin order beans",
        slug=f"admin-order-beans-{suffix}",
        description="Product for admin order tests.",
        price_cents=1890,
        stock_qty=20,
        category_id=category.id,
    )
    coupon = Coupon(
        code=f"ADMIN{suffix}".upper(),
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


def set_status(
    db: Session, order_id: str, status: str, *, payment_status: str | None = None
) -> None:
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = status
    db.add(order)
    if payment_status is not None:
        payment = db.exec(
            select(Payment).where(col(Payment.order_id) == order.id)
        ).first()
        if payment is not None:
            payment.status = payment_status
            db.add(payment)
    db.commit()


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


ADMIN_ROUTES = [
    ("get", ADMIN_ORDERS),
    ("post", f"{ADMIN_ORDERS}/{{order_id}}/ship"),
    ("post", f"{ADMIN_ORDERS}/{{order_id}}/deliver"),
    ("post", f"{ADMIN_ORDERS}/{{order_id}}/cancel"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
def test_every_admin_route_requires_authentication(
    client: TestClient, method: str, path: str
) -> None:
    url = path.format(order_id=uuid.uuid4())
    response = getattr(client, method)(url)
    assert response.status_code == 401, response.text


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
def test_every_admin_route_rejects_a_non_superuser(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    method: str,
    path: str,
) -> None:
    url = path.format(order_id=uuid.uuid4())
    response = getattr(client, method)(url, headers=normal_user_token_headers)
    assert response.status_code == 403, response.text


def test_shipping_a_paid_order_publishes_one_audit_row_and_event(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid", payment_status="succeeded")

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/ship", headers=superuser_token_headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "shipped"
    assert response.json()["user_email"]
    assert response.json()["user_id"]

    audits = [row for row in audits_for(db, order_id) if row.action == "order_shipped"]
    assert len(audits) == 1
    assert audits[0].actor_user_id is not None
    events = [e for e in events_for(db, order_id) if e.event_type == "order_shipped"]
    assert len(events) == 1
    assert events[0].payload is not None
    assert events[0].payload["previous_status"] == "paid"
    assert events[0].payload["status"] == "shipped"


def test_shipping_is_only_allowed_from_paid(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/ship", headers=superuser_token_headers
    )

    assert response.status_code == 409, response.text
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "pending"
    assert [e.event_type for e in events_for(db, order_id)] == ["order_created"]


def test_delivering_a_shipped_order_publishes_one_audit_row_and_event(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    assert (
        client.post(
            f"{ADMIN_ORDERS}/{order_id}/ship", headers=superuser_token_headers
        ).status_code
        == 200
    )

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/deliver", headers=superuser_token_headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "delivered"
    audits = [
        row for row in audits_for(db, order_id) if row.action == "order_delivered"
    ]
    assert len(audits) == 1
    events = [e for e in events_for(db, order_id) if e.event_type == "order_delivered"]
    assert len(events) == 1
    assert events[0].payload is not None
    assert events[0].payload["previous_status"] == "shipped"


def test_delivering_is_only_allowed_from_shipped(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/deliver", headers=superuser_token_headers
    )

    assert response.status_code == 409, response.text
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "paid"


def test_admin_cancel_restocks_once_and_records_the_payment_gap(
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
    # A settled payment must go through the refund flow instead, so this test
    # covers the unpaid-attempt path that still restocks.
    set_status(db, order_id, "paid", payment_status="pending")
    assert stock_of(db, shop["product"].id) == 19

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/cancel", headers=superuser_token_headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert stock_of(db, shop["product"].id) == 20
    assert [row.delta for row in movements(db, shop["product"].id)][-2:] == [-1, 1]

    audits = [
        row for row in audits_for(db, order_id) if row.action == "order_cancelled"
    ]
    assert len(audits) == 1
    assert audits[0].data is not None
    assert audits[0].data["reason"] == "admin"
    assert audits[0].data["payment_status"] == "pending"
    assert audits[0].actor_user_id is not None

    events = [e for e in events_for(db, order_id) if e.event_type == "order_cancelled"]
    assert len(events) == 1
    assert events[0].payload is not None
    assert events[0].payload["reason"] == "admin"


def test_a_settled_paid_order_cannot_be_cancelled_without_a_refund(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid", payment_status="succeeded")
    stock_before = stock_of(db, shop["product"].id)

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/cancel", headers=superuser_token_headers
    )

    assert response.status_code == 409, response.text
    assert "refund" in response.json()["detail"].lower()
    assert stock_of(db, shop["product"].id) == stock_before
    assert [e.event_type for e in events_for(db, order_id)] == ["order_created"]


def test_admin_cancel_is_only_allowed_from_paid(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    stock_before = stock_of(db, shop["product"].id)

    response = client.post(
        f"{ADMIN_ORDERS}/{order_id}/cancel", headers=superuser_token_headers
    )

    assert response.status_code == 409, response.text
    assert stock_of(db, shop["product"].id) == stock_before


def test_the_list_filters_by_status_and_paginates(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    pending = place_order(client, superuser_token_headers, shop["product"].id)
    paid = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, paid["order"]["id"], "paid")

    filtered = client.get(
        f"{ADMIN_ORDERS}?status=paid", headers=superuser_token_headers
    )
    assert filtered.status_code == 200, filtered.text
    assert [order["id"] for order in filtered.json()] == [paid["order"]["id"]]
    assert filtered.json()[0]["user_email"]

    everything = client.get(f"{ADMIN_ORDERS}?limit=1", headers=superuser_token_headers)
    assert len(everything.json()) == 1

    tail = client.get(f"{ADMIN_ORDERS}?skip=1&limit=1", headers=superuser_token_headers)
    assert tail.json()[0]["id"] != everything.json()[0]["id"]
    assert pending["order"]["id"] in {
        everything.json()[0]["id"],
        tail.json()[0]["id"],
    }

    invalid = client.get(
        f"{ADMIN_ORDERS}?status=teleported", headers=superuser_token_headers
    )
    assert invalid.status_code == 422


def test_two_parallel_ships_publish_once(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")

    def ship(_: int) -> int:
        return client.post(
            f"{ADMIN_ORDERS}/{order_id}/ship", headers=superuser_token_headers
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(ship, range(2)))

    assert codes == [200, 409]
    assert (
        len([e for e in events_for(db, order_id) if e.event_type == "order_shipped"])
        == 1
    )
