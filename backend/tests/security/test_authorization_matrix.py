"""The authorization audit, executed.

Customer resources must answer 404 for another user's id (never 403 with
existence), and admin routes must be closed to anonymous and non-superuser
callers. The template-owned /items handler is deliberately excluded: it answers
403 for a foreign existing item (recorded as the one existence leak, P5.2 G5)
and changing it would alter template semantics.

Runs only inside the isolated backend runner, never against the lab database.
"""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete

from app.audit.models import AuditLog
from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.orders.models import Order, OrderItem
from app.outbox.models import OutboxEvent
from app.payments.models import Payment
from app.refunds.models import RefundRequest
from app.reviews.models import Review
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR


@pytest.fixture()
def owned(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Authz matrix", slug=f"authz-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Authz product",
        slug=f"authz-product-{suffix}",
        description="For the authorization matrix.",
        price_cents=1000,
        stock_qty=10,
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
        db.exec(delete(AuditLog))
        db.exec(delete(OutboxEvent))
        db.commit()
        db.exec(delete(CartItem))
        db.exec(delete(Cart))
        db.commit()
        db.exec(delete(Address))
        db.commit()
        db.exec(
            delete(StockMovement).where(col(StockMovement.product_id) == product.id)
        )
        db.commit()
        db.exec(delete(Product).where(col(Product.id) == product.id))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.commit()


def owner_fixtures(
    client: TestClient, db: Session, headers: dict[str, str], product_id: uuid.UUID
) -> dict[str, str]:
    """An address, a cart item, a delivered order and a review, all owned."""
    address = client.post(
        f"{API}/addresses/",
        headers=headers,
        json={
            "full_name": "Owner",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    item = client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": 1},
    )
    checkout = client.post(
        f"{API}/checkout",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": "4242424242424242",
        },
    )
    order_id = checkout.json()["order"]["id"]
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = "delivered"
    db.add(order)
    db.commit()
    detail = client.get(f"{API}/orders/{order_id}", headers=headers).json()
    review = client.post(
        f"{API}/reviews",
        headers=headers,
        json={
            "order_item_id": detail["items"][0]["id"],
            "rating": 5,
            "body": "Fine.",
        },
    )
    assert review.status_code == 201, review.text
    return {
        "address_id": address.json()["id"],
        "cart_item_id": item.json()["items"][0]["id"],
        "order_id": order_id,
        "review_id": review.json()["id"],
    }


CUSTOMER_ROUTES = [
    ("delete", "/addresses/{address_id}", "address_id"),
    ("patch", "/cart/items/{cart_item_id}", "cart_item_id"),
    ("delete", "/cart/items/{cart_item_id}", "cart_item_id"),
    ("get", "/orders/{order_id}", "order_id"),
    ("post", "/orders/{order_id}/cancel", "order_id"),
    ("post", "/orders/{order_id}/refund-requests", "order_id"),
    ("get", "/orders/{order_id}/refund-requests", "order_id"),
    ("patch", "/reviews/{review_id}", "review_id"),
]


@pytest.mark.parametrize(("method", "path", "field"), CUSTOMER_ROUTES)
def test_another_user_gets_404_never_403(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    owned: dict[str, Any],
    method: str,
    path: str,
    field: str | None,
) -> None:
    ids = owner_fixtures(client, db, superuser_token_headers, owned["product"].id)
    url = path.format(**ids) if field else path

    kwargs: dict[str, Any] = {"headers": normal_user_token_headers}
    if method in {"post", "patch"}:
        # Cart item patches need a body shape that passes validation, so the
        # request reaches the ownership check this test is about.
        kwargs["json"] = {"quantity": 1} if "cart/items" in path else {}
    response = getattr(client, method)(f"{API}{url}", **kwargs)

    assert response.status_code == 404, (method, path, response.text)


ADMIN_ROUTES = [
    ("get", "/admin/orders", None),
    ("get", "/admin/refund-requests", None),
    ("get", "/admin/audit", None),
    ("get", "/admin/events", None),
    ("get", "/admin/products", None),
    ("post", "/admin/orders/{order_id}/ship", "order_id"),
    ("post", "/admin/orders/{order_id}/deliver", "order_id"),
    ("post", "/admin/orders/{order_id}/cancel", "order_id"),
    ("patch", "/admin/reviews/{review_id}/hide", "review_id"),
    ("patch", "/admin/reviews/{review_id}/unhide", "review_id"),
]


@pytest.mark.parametrize(("method", "path", "field"), ADMIN_ROUTES)
def test_admin_routes_are_closed_to_anonymous(
    client: TestClient, method: str, path: str, field: str | None
) -> None:
    url = path.format(**{field: uuid.uuid4()} if field else {})
    response = getattr(client, method)(f"{API}{url}")
    assert response.status_code == 401, (method, path, response.text)


@pytest.mark.parametrize(("method", "path", "field"), ADMIN_ROUTES)
def test_admin_routes_are_closed_to_a_normal_user(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    method: str,
    path: str,
    field: str | None,
) -> None:
    url = path.format(**{field: uuid.uuid4()} if field else {})
    kwargs: dict[str, Any] = {"headers": normal_user_token_headers}
    if method == "patch":
        kwargs["json"] = {"reason": "no"}
    response = getattr(client, method)(f"{API}{url}", **kwargs)
    assert response.status_code == 403, (method, path, response.text)


def test_a_foreign_admin_action_does_not_mutate(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    owned: dict[str, Any],
) -> None:
    ids = owner_fixtures(client, db, superuser_token_headers, owned["product"].id)

    response = client.post(
        f"{API}/admin/orders/{ids['order_id']}/ship",
        headers=normal_user_token_headers,
    )

    assert response.status_code == 403
    db.expire_all()
    order = db.get(Order, uuid.UUID(ids["order_id"]))
    assert order is not None and order.status == "delivered"
