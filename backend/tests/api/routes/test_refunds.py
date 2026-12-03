"""Customer refund requests (P4.5)."""

import uuid
from collections.abc import Generator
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
from app.refunds.models import RefundRequest
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Refund tests", slug=f"refund-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Refund beans",
        slug=f"refund-beans-{suffix}",
        description="Product for refund tests.",
        price_cents=1890,
        stock_qty=20,
        category_id=category.id,
    )
    db.add(product)
    db.commit()
    db.refresh(product)

    try:
        yield {"product": product, "category": category}
    finally:
        db.rollback()
        db.exec(delete(RefundRequest))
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


def place_order(
    client: TestClient, headers: dict[str, str], product_id: uuid.UUID
) -> dict[str, Any]:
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


def set_status(db: Session, order_id: str, status: str) -> None:
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = status
    db.add(order)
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


@pytest.mark.parametrize("status", ["paid", "shipped", "delivered"])
def test_a_paid_shipped_or_delivered_order_can_request_a_full_refund(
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
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={"reason": "The beans arrived stale."},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "requested"
    assert body["previous_order_status"] == status
    assert body["amount_cents"] == placed["payment"]["amount_cents"]
    assert body["reason"] == "The beans arrived stale."

    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "refund_requested"
    events = [e for e in events_for(db, order_id) if e.event_type == "refund_requested"]
    assert len(events) == 1
    assert events[0].payload is not None
    assert events[0].payload["amount_cents"] == body["amount_cents"]


@pytest.mark.parametrize(
    "status", ["pending", "cancelled", "refund_requested", "refunded"]
)
def test_only_a_settled_order_can_request_a_refund(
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
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={},
    )

    assert response.status_code == 409, response.text


def test_one_active_request_per_order(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    first = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={},
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={},
    )

    assert second.status_code == 409, second.text
    db.expire_all()
    assert (
        db.exec(
            select(RefundRequest).where(
                col(RefundRequest.order_id) == uuid.UUID(order_id)
            )
        ).all()
    ).__len__() == 1


def test_another_user_cannot_request_a_refund_for_my_order(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")

    response = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=normal_user_token_headers,
        json={},
    )

    assert response.status_code == 404, response.text
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "paid"


def test_requesting_a_refund_requires_authentication(
    client: TestClient, shop: dict[str, Any]
) -> None:
    response = client.post(f"{API}/orders/{uuid.uuid4()}/refund-requests", json={})
    assert response.status_code == 401


def test_the_customer_can_read_their_own_refund_requests(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    created = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={"reason": "Stale beans."},
    )
    assert created.status_code == 200, created.text

    response = client.get(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200, response.text
    rows = response.json()
    assert [row["id"] for row in rows] == [created.json()["id"]]
    assert rows[0]["status"] == "requested"
    assert rows[0]["reason"] == "Stale beans."


def test_reading_refund_requests_is_owner_scoped(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    created = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={},
    )
    assert created.status_code == 200, created.text

    foreign = client.get(
        f"{API}/orders/{order_id}/refund-requests",
        headers=normal_user_token_headers,
    )

    assert foreign.status_code == 404, foreign.text


def test_an_order_without_requests_returns_an_empty_list(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")

    response = client.get(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200, response.text
    assert response.json() == []


def test_the_history_is_newest_first(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    first = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={"reason": "First attempt."},
    )
    assert first.status_code == 200, first.text
    rejected = client.post(
        f"{API}/admin/refund-requests/{first.json()['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "Outside the window."},
    )
    assert rejected.status_code == 200, rejected.text
    second = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={"reason": "Second attempt."},
    )
    assert second.status_code == 200, second.text

    response = client.get(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200, response.text
    rows = response.json()
    assert [row["id"] for row in rows] == [
        second.json()["id"],
        first.json()["id"],
    ]
    assert [row["status"] for row in rows] == ["requested", "rejected"]
    assert rows[1]["decided_reason"] == "Outside the window."


def test_reading_refund_requests_requires_authentication(
    client: TestClient, shop: dict[str, Any]
) -> None:
    response = client.get(f"{API}/orders/{uuid.uuid4()}/refund-requests")
    assert response.status_code == 401


def withdraw_url(order_id: str, request_id: str) -> str:
    return f"{API}/orders/{order_id}/refund-requests/{request_id}/withdraw"


def request_refund(
    client: TestClient,
    db: Session,
    headers: dict[str, str],
    order_id: str,
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    response = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=headers,
        json={"reason": reason},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_withdrawing_restores_the_previous_status(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    request = request_refund(client, db, superuser_token_headers, order_id)

    response = client.post(
        withdraw_url(order_id, request["id"]), headers=superuser_token_headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "withdrawn"

    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "paid"
    events = [
        event
        for event in db.exec(
            select(OutboxEvent).where(col(OutboxEvent.entity_id) == uuid.UUID(order_id))
        ).all()
        if event.event_type == "refund_withdrawn"
    ]
    assert len(events) == 1
    assert events[0].payload is not None
    assert events[0].payload["previous_status"] == "paid"
    audits = [
        row
        for row in db.exec(
            select(AuditLog).where(col(AuditLog.entity_id) == uuid.UUID(order_id))
        ).all()
        if row.action == "refund_withdrawn"
    ]
    assert len(audits) == 1


def test_only_an_under_review_request_can_be_withdrawn(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    request = request_refund(client, db, superuser_token_headers, order_id)
    approved = client.post(
        f"{API}/admin/refund-requests/{request['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "Outside the window."},
    )
    assert approved.status_code == 200, approved.text

    response = client.post(
        withdraw_url(order_id, request["id"]), headers=superuser_token_headers
    )

    assert response.status_code == 409, response.text


def test_withdrawing_twice_is_a_conflict(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    request = request_refund(client, db, superuser_token_headers, order_id)
    first = client.post(
        withdraw_url(order_id, request["id"]), headers=superuser_token_headers
    )
    assert first.status_code == 200, first.text

    second = client.post(
        withdraw_url(order_id, request["id"]), headers=superuser_token_headers
    )

    assert second.status_code == 409, second.text


def test_another_user_cannot_withdraw(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    request = request_refund(client, db, superuser_token_headers, order_id)

    response = client.post(
        withdraw_url(order_id, request["id"]),
        headers=normal_user_token_headers,
    )

    assert response.status_code == 404, response.text
    db.expire_all()
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None and order.status == "refund_requested"


def test_the_cap_allows_two_requests_and_refuses_the_third(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")

    first = request_refund(client, db, superuser_token_headers, order_id)
    rejected = client.post(
        f"{API}/admin/refund-requests/{first['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "Outside the window."},
    )
    assert rejected.status_code == 200, rejected.text

    second = request_refund(client, db, superuser_token_headers, order_id)
    withdrawn = client.post(
        withdraw_url(order_id, second["id"]), headers=superuser_token_headers
    )
    assert withdrawn.status_code == 200, withdrawn.text

    third = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=superuser_token_headers,
        json={},
    )

    assert third.status_code == 409, third.text
    assert "two refund requests" in third.json()["detail"].lower()


def test_a_whitespace_only_rejection_reason_is_rejected(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    """The service stores the reason verbatim, so the schema must refuse blanks."""
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    order_id = placed["order"]["id"]
    set_status(db, order_id, "paid")
    request = request_refund(client, db, superuser_token_headers, order_id)

    response = client.post(
        f"{API}/admin/refund-requests/{request['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "   "},
    )

    assert response.status_code == 422, response.text
    db.expire_all()
    stored = db.get(RefundRequest, uuid.UUID(request["id"]))
    assert stored is not None and stored.status == "requested"
