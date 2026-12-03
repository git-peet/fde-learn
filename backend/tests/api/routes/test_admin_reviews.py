"""Superuser review moderation: soft hide and unhide (P5.1)."""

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


@pytest.fixture()
def reviewed(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Moderation tests", slug=f"moderation-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Moderation product",
        slug=f"moderation-product-{suffix}",
        description="For moderation tests.",
        price_cents=1000,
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


def make_review(
    client: TestClient, db: Session, headers: dict[str, str], product_id: uuid.UUID
) -> dict[str, Any]:
    client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": 1},
    )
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
    checkout = client.post(
        f"{API}/checkout",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": SUCCESSFUL_TEST_CARD,
        },
    )
    order_id = checkout.json()["order"]["id"]
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = "delivered"
    db.add(order)
    db.commit()
    detail = client.get(f"{API}/orders/{order_id}", headers=headers).json()
    created = client.post(
        f"{API}/reviews",
        headers=headers,
        json={
            "order_item_id": detail["items"][0]["id"],
            "rating": 5,
            "body": "Great beans.",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


def test_hiding_requires_a_superuser(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    reviewed: dict[str, Any],
) -> None:
    created = make_review(client, db, superuser_token_headers, reviewed["product"].id)

    response = client.patch(
        f"{API}/admin/reviews/{created['id']}/hide",
        headers=normal_user_token_headers,
        json={"reason": "Nope."},
    )

    assert response.status_code == 403, response.text


def test_hiding_requires_a_reason(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    reviewed: dict[str, Any],
) -> None:
    created = make_review(client, db, superuser_token_headers, reviewed["product"].id)

    response = client.patch(
        f"{API}/admin/reviews/{created['id']}/hide",
        headers=superuser_token_headers,
        json={},
    )

    assert response.status_code == 422, response.text


def test_hide_keeps_the_row_and_records_the_moderation(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    reviewed: dict[str, Any],
) -> None:
    created = make_review(client, db, superuser_token_headers, reviewed["product"].id)

    hidden = client.patch(
        f"{API}/admin/reviews/{created['id']}/hide",
        headers=superuser_token_headers,
        json={"reason": "Contains personal data."},
    )

    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["hidden_at"] is not None
    db.expire_all()
    row = db.get(Review, uuid.UUID(created["id"]))
    assert row is not None
    assert row.hidden_reason == "Contains personal data."
    assert row.hidden_by_user_id is not None
    audits = [
        entry
        for entry in db.exec(select(AuditLog)).all()
        if entry.action == "review_hidden"
    ]
    assert len(audits) == 1
    assert audits[0].data is not None
    assert audits[0].data["reason"] == "Contains personal data."


def test_unhide_restores_the_review(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    reviewed: dict[str, Any],
) -> None:
    created = make_review(client, db, superuser_token_headers, reviewed["product"].id)
    client.patch(
        f"{API}/admin/reviews/{created['id']}/hide",
        headers=superuser_token_headers,
        json={"reason": "Mistake."},
    )

    restored = client.patch(
        f"{API}/admin/reviews/{created['id']}/unhide",
        headers=superuser_token_headers,
    )

    assert restored.status_code == 200, restored.text
    assert restored.json()["hidden_at"] is None
    detail = client.get(f"{API}/products/{reviewed['product'].slug}")
    assert detail.json()["review_count"] == 1


def test_hiding_an_unknown_review_is_404(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.patch(
        f"{API}/admin/reviews/{uuid.uuid4()}/hide",
        headers=superuser_token_headers,
        json={"reason": "Ghost."},
    )
    assert response.status_code == 404, response.text


def test_a_whitespace_only_hide_reason_is_rejected(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    reviewed: dict[str, Any],
) -> None:
    created = make_review(client, db, superuser_token_headers, reviewed["product"].id)
    before = len(
        [
            row
            for row in db.exec(select(AuditLog)).all()
            if row.action == "review_hidden"
        ]
    )

    response = client.patch(
        f"{API}/admin/reviews/{created['id']}/hide",
        headers=superuser_token_headers,
        json={"reason": "   "},
    )

    assert response.status_code == 422, response.text
    db.expire_all()
    row = db.get(Review, uuid.UUID(created["id"]))
    assert row is not None and row.hidden_at is None
    after = len(
        [
            entry
            for entry in db.exec(select(AuditLog)).all()
            if entry.action == "review_hidden"
        ]
    )
    assert after == before
