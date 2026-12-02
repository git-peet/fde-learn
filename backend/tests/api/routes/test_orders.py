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
        # Room for the tests that place several orders in one run.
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


def _order_id(placed: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(placed["order"]["id"])


def _user_id(client: TestClient, headers: dict[str, str]) -> uuid.UUID:
    response = client.get(f"{API}/users/me", headers=headers)
    assert response.status_code == 200, response.text
    return uuid.UUID(response.json()["id"])


def test_the_list_returns_only_the_callers_orders(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    mine = client.get(f"{API}/orders", headers=superuser_token_headers)
    assert mine.status_code == 200, mine.text
    assert [order["id"] for order in mine.json()] == [placed["order"]["id"]]

    theirs = client.get(f"{API}/orders", headers=normal_user_token_headers)
    assert theirs.status_code == 200, theirs.text
    assert theirs.json() == []


def test_the_list_is_newest_first_with_a_stable_tie_break(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    first = place_order(client, superuser_token_headers, shop["product"].id)
    second = place_order(client, superuser_token_headers, shop["product"].id)

    first_row = db.get(Order, _order_id(first))
    second_row = db.get(Order, _order_id(second))
    assert first_row is not None and second_row is not None
    second_row.created_at = first_row.created_at
    db.add(second_row)
    db.commit()

    listed = client.get(f"{API}/orders", headers=superuser_token_headers).json()
    assert [order["id"] for order in listed] == [
        max(first["order"]["id"], second["order"]["id"]),
        min(first["order"]["id"], second["order"]["id"]),
    ]


def test_the_list_paginates(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = [
        place_order(client, superuser_token_headers, shop["product"].id)
        for _ in range(3)
    ]
    all_ids = [
        order["id"]
        for order in client.get(
            f"{API}/orders", headers=superuser_token_headers
        ).json()
    ]
    assert len(all_ids) == 3

    page = client.get(
        f"{API}/orders?skip=0&limit=2", headers=superuser_token_headers
    )
    assert [order["id"] for order in page.json()] == all_ids[:2]

    tail = client.get(
        f"{API}/orders?skip=2&limit=2", headers=superuser_token_headers
    )
    assert [order["id"] for order in tail.json()] == all_ids[2:]
    assert placed  # every order came from checkout


def test_the_list_requires_authentication(client: TestClient) -> None:
    assert client.get(f"{API}/orders").status_code == 401


def test_the_detail_includes_the_timeline(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    placed = place_order(client, superuser_token_headers, shop["product"].id)

    response = client.get(
        f"{API}/orders/{placed['order']['id']}", headers=superuser_token_headers
    )
    assert response.status_code == 200, response.text
    timeline = response.json()["timeline"]
    assert [entry["event_type"] for entry in timeline] == ["order_created"]
    assert timeline[0]["created_at"]


def test_an_order_without_events_has_an_empty_timeline(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    # Orders created before P4.2 have no outbox rows and no backfill.
    legacy = Order(
        user_id=_user_id(client, superuser_token_headers),
        status="pending",
        subtotal_cents=1000,
        total_cents=1000,
        shipping_full_name="Sanne de Vries",
        shipping_line1="Keizersgracht 1",
        shipping_city="Amsterdam",
        shipping_postal_code="1015 CJ",
        shipping_country="NL",
        idempotency_key=uuid.uuid4().hex,
    )
    db.add(legacy)
    db.commit()
    db.refresh(legacy)

    response = client.get(
        f"{API}/orders/{legacy.id}", headers=superuser_token_headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["timeline"] == []
