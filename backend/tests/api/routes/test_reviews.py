"""Customer reviews: eligibility, uniqueness, aggregates and moderation (P5.1)."""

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
from app.payments.mock import SUCCESSFUL_TEST_CARD
from app.payments.models import Payment
from app.refunds.models import RefundRequest
from app.reviews.models import Review
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR
REVIEWS_URL = f"{API}/reviews"


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Review tests", slug=f"review-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Review beans",
        slug=f"review-beans-{suffix}",
        description="Product for review tests.",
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
        db.exec(delete(Review))
        db.exec(delete(RefundRequest))
        db.exec(delete(Payment))
        db.exec(delete(OrderItem))
        db.exec(delete(Order))
        db.commit()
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
        f"{API}/addresses/",
        headers=headers,
        json={
            "full_name": "Sanne de Vries",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    assert address.status_code == 201, address.text
    checkout = client.post(
        f"{API}/checkout",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": SUCCESSFUL_TEST_CARD,
        },
    )
    assert checkout.status_code == 201, checkout.text
    order_id = checkout.json()["order"]["id"]
    detail = client.get(f"{API}/orders/{order_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    return {"order_id": order_id, "item_id": detail.json()["items"][0]["id"]}


def set_status(db: Session, order_id: str, status: str) -> None:
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = status
    db.add(order)
    db.commit()


def review(
    client: TestClient,
    headers: dict[str, str],
    item_id: str,
    *,
    rating: int = 5,
    body: str = "Lovely beans.",
) -> Any:
    return client.post(
        REVIEWS_URL,
        headers=headers,
        json={"order_item_id": item_id, "rating": rating, "body": body},
    )


def aggregate(client: TestClient, slug: str) -> tuple[float | None, int]:
    response = client.get(f"{API}/products/{slug}")
    assert response.status_code == 200, response.text
    body = response.json()
    return body["rating_average"], body["review_count"]


def test_a_delivered_purchase_can_be_reviewed(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")

    response = review(client, superuser_token_headers, placed["item_id"])

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["rating"] == 5
    assert body["order_item_id"] == placed["item_id"]
    # The seeded superuser has no full name, so the fallback is used.
    assert body["author_name"] == "Customer"


@pytest.mark.parametrize("status", ["pending", "paid", "shipped", "cancelled"])
def test_an_undelivered_order_cannot_be_reviewed(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    status: str,
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], status)

    response = review(client, superuser_token_headers, placed["item_id"])

    assert response.status_code == 409, response.text
    assert "delivered" in response.json()["detail"]


def test_someone_elses_purchase_cannot_be_reviewed(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")

    response = review(client, normal_user_token_headers, placed["item_id"])

    assert response.status_code == 404, response.text
    db.expire_all()
    assert db.exec(select(Review)).all() == []


def test_a_second_review_for_one_purchase_is_a_conflict(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    first = review(client, superuser_token_headers, placed["item_id"])
    assert first.status_code == 201, first.text

    second = review(client, superuser_token_headers, placed["item_id"], rating=1)

    assert second.status_code == 409, second.text
    assert "already reviewed" in second.json()["detail"].lower()


def test_an_unrelated_integrity_failure_is_not_reported_as_a_duplicate(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A foreign-key failure must surface as an error, never as 'already reviewed'."""
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    # Remove the item behind the service's back so the insert violates the FK.
    db.exec(delete(OrderItem).where(col(OrderItem.id) == uuid.UUID(placed["item_id"])))
    db.commit()

    response = review(client, superuser_token_headers, placed["item_id"])

    assert response.status_code == 404, response.text


def test_the_aggregate_and_list_cover_visible_reviews_only(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    slug = shop["product"].slug
    first = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, first["order_id"], "delivered")
    assert (
        review(client, superuser_token_headers, first["item_id"], rating=5).status_code
        == 201
    )

    second = place_order(client, normal_user_token_headers, shop["product"].id)
    set_status(db, second["order_id"], "delivered")
    assert (
        review(
            client, normal_user_token_headers, second["item_id"], rating=3
        ).status_code
        == 201
    )

    assert aggregate(client, slug) == (4.0, 2)

    hidden = db.exec(select(Review).order_by(col(Review.rating))).first()
    assert hidden is not None
    hide = client.patch(
        f"{API}/admin/reviews/{hidden.id}/hide",
        headers=superuser_token_headers,
        json={"reason": "Off-topic."},
    )
    assert hide.status_code == 200, hide.text

    assert aggregate(client, slug) == (5.0, 1)
    listed = client.get(f"{API}/products/{slug}/reviews")
    assert listed.status_code == 200, listed.text
    assert [row["rating"] for row in listed.json()["data"]] == [5]

    db.expire_all()
    kept = db.get(Review, hidden.id)
    assert kept is not None and kept.hidden_at is not None
    assert kept.hidden_reason == "Off-topic."


def test_editing_a_review_updates_the_aggregate(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    created = review(client, superuser_token_headers, placed["item_id"], rating=2)
    assert created.status_code == 201
    assert aggregate(client, shop["product"].slug) == (2.0, 1)

    edited = client.patch(
        f"{REVIEWS_URL}/{created.json()['id']}",
        headers=superuser_token_headers,
        json={"rating": 5},
    )

    assert edited.status_code == 200, edited.text
    assert aggregate(client, shop["product"].slug) == (5.0, 1)


def test_a_product_without_reviews_has_a_null_average(
    client: TestClient, shop: dict[str, Any]
) -> None:
    assert aggregate(client, shop["product"].slug) == (None, 0)
    listed = client.get(f"{API}/products/{shop['product'].slug}/reviews")
    assert listed.status_code == 200
    assert listed.json()["data"] == []


def test_my_reviews_carry_the_order_item(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    created = review(client, superuser_token_headers, placed["item_id"])
    assert created.status_code == 201

    mine = client.get(f"{REVIEWS_URL}/mine", headers=superuser_token_headers)

    assert mine.status_code == 200, mine.text
    assert [row["order_item_id"] for row in mine.json()] == [placed["item_id"]]


def test_a_refund_after_delivery_keeps_the_review(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    created = review(client, superuser_token_headers, placed["item_id"], rating=4)
    assert created.status_code == 201
    assert aggregate(client, shop["product"].slug) == (4.0, 1)

    requested = client.post(
        f"{API}/orders/{placed['order_id']}/refund-requests",
        headers=superuser_token_headers,
        json={"reason": "Changed my mind."},
    )
    assert requested.status_code == 200, requested.text
    rejected = client.post(
        f"{API}/admin/refund-requests/{requested.json()['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "Outside the window."},
    )
    assert rejected.status_code == 200, rejected.text

    assert aggregate(client, shop["product"].slug) == (4.0, 1)
    db.expire_all()
    assert db.exec(select(Review)).all() != []


def test_an_edit_keeps_a_hidden_review_hidden(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    created = review(client, superuser_token_headers, placed["item_id"])
    assert created.status_code == 201
    hidden = client.patch(
        f"{API}/admin/reviews/{created.json()['id']}/hide",
        headers=superuser_token_headers,
        json={"reason": "Spam."},
    )
    assert hidden.status_code == 200

    edited = client.patch(
        f"{REVIEWS_URL}/{created.json()['id']}",
        headers=superuser_token_headers,
        json={"body": "Rewritten, still spam."},
    )

    assert edited.status_code == 200, edited.text
    assert edited.json()["hidden_at"] is not None
    assert aggregate(client, shop["product"].slug) == (None, 0)


def test_a_whitespace_only_body_is_rejected_on_create(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    """min_length counts characters, so the schema must reject '   ' itself."""
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")

    response = review(client, superuser_token_headers, placed["item_id"], body="   ")

    assert response.status_code == 422, response.text
    db.expire_all()
    assert db.exec(select(Review)).all() == []


def test_a_whitespace_only_edit_is_rejected_and_leaves_the_body_alone(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)
    set_status(db, placed["order_id"], "delivered")
    created = review(client, superuser_token_headers, placed["item_id"], body="Solid.")
    assert created.status_code == 201

    response = client.patch(
        f"{REVIEWS_URL}/{created.json()['id']}",
        headers=superuser_token_headers,
        json={"body": "   "},
    )

    assert response.status_code == 422, response.text
    db.expire_all()
    stored = db.get(Review, uuid.UUID(created.json()["id"]))
    assert stored is not None and stored.body == "Solid."


def test_the_callers_review_list_is_paginated(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    assert (
        client.get(
            f"{REVIEWS_URL}/mine?limit=101", headers=superuser_token_headers
        ).status_code
        == 422
    )
    ok = client.get(
        f"{REVIEWS_URL}/mine?skip=0&limit=1", headers=superuser_token_headers
    )
    assert ok.status_code == 200, ok.text
