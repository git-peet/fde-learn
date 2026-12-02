"""Tests for the customer order read endpoint (P3.5)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, select

from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.orders.models import Order, OrderItem
from app.payments.mock import SUCCESSFUL_TEST_CARD
from app.payments.models import Payment
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Order read tests", slug=f"order-read-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Order read beans",
        slug=f"order-read-beans-{suffix}",
        description="Product for order read tests.",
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


def test_the_owner_can_read_their_order(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    response = client.get(
        f"{API}/orders/{placed['order']['id']}", headers=superuser_token_headers
    )

    assert response.status_code == 200, response.text
    content = response.json()
    assert content["id"] == placed["order"]["id"]
    assert content["status"] == "pending"
    assert content["total_cents"] == placed["order"]["total_cents"]
    assert content["shipping_address"]["city"] == "Amsterdam"
    assert [item["name"] for item in content["items"]] == ["Order read beans"]


def test_another_user_cannot_read_the_order(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    response = client.get(
        f"{API}/orders/{placed['order']['id']}",
        headers=normal_user_token_headers,
    )

    assert response.status_code == 404


def test_an_unknown_order_returns_404(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.get(
        f"{API}/orders/{uuid.uuid4()}", headers=superuser_token_headers
    )

    assert response.status_code == 404


def test_reading_an_order_requires_authentication(
    client: TestClient, shop: dict[str, Any]
) -> None:
    assert client.get(f"{API}/orders/{uuid.uuid4()}").status_code == 401
