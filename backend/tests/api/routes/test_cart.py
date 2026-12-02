"""Tests for the server-side cart and coupon application (P2.2)."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.catalog.models import Category, Product
from app.core.config import settings
from app.shop.models import Cart, CartItem, Coupon

CART_URL = f"{settings.API_V1_STR}/cart"
ITEMS_URL = f"{CART_URL}/items"
COUPON_URL = f"{CART_URL}/coupon"


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    """Two products (one inactive) and coupons in every validity state."""
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(UTC)

    category = Category(name="Cart tests", slug=f"cart-tests-{suffix}")
    db.add(category)
    db.flush()

    beans = Product(
        name="Cart beans",
        slug=f"cart-beans-{suffix}",
        description="Active product for cart tests.",
        price_cents=1890,
        stock_qty=24,
        category_id=category.id,
    )
    retired = Product(
        name="Retired beans",
        slug=f"retired-beans-{suffix}",
        description="Inactive product for cart tests.",
        price_cents=1000,
        stock_qty=3,
        is_active=False,
        category_id=category.id,
    )
    db.add_all([beans, retired])
    db.flush()

    coupons = {
        "percent": Coupon(
            code=f"PERCENT{suffix}".upper(),
            discount_type="percent",
            percent_off=25,
        ),
        "amount": Coupon(
            code=f"AMOUNT{suffix}".upper(),
            discount_type="amount",
            amount_off_cents=5000,
        ),
        "expired": Coupon(
            code=f"EXPIRED{suffix}".upper(),
            discount_type="percent",
            percent_off=50,
            valid_until=now - timedelta(days=1),
        ),
        "future": Coupon(
            code=f"FUTURE{suffix}".upper(),
            discount_type="percent",
            percent_off=50,
            valid_from=now + timedelta(days=1),
        ),
        "exhausted": Coupon(
            code=f"USEDUP{suffix}".upper(),
            discount_type="percent",
            percent_off=50,
            max_uses=1,
            used_count=1,
        ),
    }
    db.add_all(list(coupons.values()))
    db.commit()
    for coupon in coupons.values():
        db.refresh(coupon)

    try:
        yield {
            "beans": beans,
            "retired": retired,
            "coupons": coupons,
            "category": category,
        }
    finally:
        db.exec(delete(CartItem))
        db.exec(delete(Cart))
        db.commit()
        db.exec(
            delete(Coupon).where(
                col(Coupon.code).in_(
                    [coupon.code for coupon in coupons.values()]
                )
            )
        )
        db.commit()
        db.exec(delete(Product).where(col(Product.id).in_([beans.id, retired.id])))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.commit()


def add_item(
    client: TestClient,
    headers: dict[str, str],
    product_id: uuid.UUID,
    quantity: int = 1,
) -> Any:
    return client.post(
        ITEMS_URL,
        headers=headers,
        json={"product_id": str(product_id), "quantity": quantity},
    )


def cart_count(db: Session, user_id: uuid.UUID) -> int:
    return db.exec(
        select(func.count()).select_from(Cart).where(col(Cart.user_id) == user_id)
    ).one()


def used_count(db: Session, coupon: Coupon) -> int:
    db.expire_all()
    refreshed = db.get(Coupon, coupon.id)
    assert refreshed is not None
    return refreshed.used_count


def test_empty_cart_is_returned_without_creating_a_row(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    response = client.get(CART_URL, headers=superuser_token_headers)

    assert response.status_code == 200
    content = response.json()
    assert content["id"] is None
    assert content["status"] == "open"
    assert content["items"] == []
    assert content["item_count"] == 0
    assert content["subtotal_cents"] == 0
    assert content["discount_cents"] == 0
    assert content["total_cents"] == 0
    assert content["coupon"] is None


def test_adding_an_item_creates_the_cart(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    response = add_item(client, superuser_token_headers, product.id, 2)

    assert response.status_code == 200, response.text
    content = response.json()
    assert content["id"] is not None
    assert content["item_count"] == 2
    assert content["subtotal_cents"] == product.price_cents * 2
    assert content["discount_cents"] == 0
    assert content["total_cents"] == product.price_cents * 2

    item = content["items"][0]
    assert item["product_id"] == str(product.id)
    assert item["unit_price_cents"] == product.price_cents
    assert item["quantity"] == 2
    assert item["line_total_cents"] == product.price_cents * 2
    assert item["stock_qty"] == product.stock_qty
    assert item["is_active"] is True

    cart = db.exec(
        select(Cart).where(col(Cart.id) == content["id"])
    ).one()
    assert cart.user_id is not None


def test_adding_the_same_product_raises_the_quantity(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    add_item(client, superuser_token_headers, product.id, 1)
    content = add_item(client, superuser_token_headers, product.id, 2).json()

    assert len(content["items"]) == 1
    assert content["items"][0]["quantity"] == 3
    assert content["item_count"] == 3


@pytest.mark.parametrize("quantity", [0, 100, -1])
def test_invalid_quantities_are_rejected(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    quantity: int,
) -> None:
    response = add_item(
        client, superuser_token_headers, shop["beans"].id, quantity
    )

    assert response.status_code == 422


def test_combining_adds_cannot_exceed_the_line_limit(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    assert add_item(client, superuser_token_headers, product.id, 60).status_code == 200

    response = add_item(client, superuser_token_headers, product.id, 60)

    assert response.status_code == 409


def test_inactive_product_cannot_be_added(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    response = add_item(
        client, superuser_token_headers, shop["retired"].id, 1
    )

    assert response.status_code == 409
    assert client.get(CART_URL, headers=superuser_token_headers).json()["items"] == []


def test_unknown_product_returns_404(
    client: TestClient, superuser_token_headers: dict[str, str], shop: dict[str, Any]
) -> None:
    response = add_item(client, superuser_token_headers, uuid.uuid4(), 1)

    assert response.status_code == 404


def test_stock_is_advisory_at_cart_time(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    response = add_item(client, superuser_token_headers, product.id, 50)

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["quantity"] == 50
    assert item["stock_qty"] == product.stock_qty


def test_update_and_remove_a_cart_item(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    cart = add_item(client, superuser_token_headers, product.id, 2).json()
    item_id = cart["items"][0]["id"]

    patched = client.patch(
        f"{ITEMS_URL}/{item_id}",
        headers=superuser_token_headers,
        json={"quantity": 5},
    )
    assert patched.status_code == 200
    assert patched.json()["items"][0]["quantity"] == 5
    assert patched.json()["total_cents"] == product.price_cents * 5

    removed = client.delete(
        f"{ITEMS_URL}/{item_id}", headers=superuser_token_headers
    )
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert removed.json()["total_cents"] == 0


def test_cart_items_are_owner_scoped(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    cart = add_item(client, superuser_token_headers, product.id, 2).json()
    item_id = cart["items"][0]["id"]

    assert (
        client.patch(
            f"{ITEMS_URL}/{item_id}",
            headers=normal_user_token_headers,
            json={"quantity": 3},
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"{ITEMS_URL}/{item_id}", headers=normal_user_token_headers
        ).status_code
        == 404
    )
    assert client.get(CART_URL, headers=normal_user_token_headers).json()["items"] == []
    assert len(client.get(CART_URL, headers=superuser_token_headers).json()["items"]) == 1


def test_each_user_gets_their_own_cart(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    first = add_item(client, superuser_token_headers, product.id, 1).json()
    second = add_item(client, normal_user_token_headers, product.id, 2).json()

    assert first["id"] != second["id"]
    assert first["item_count"] == 1
    assert second["item_count"] == 2


def test_percent_coupon_is_applied(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    add_item(client, superuser_token_headers, product.id, 2)
    response = client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"]["percent"].code.lower()},
    )

    assert response.status_code == 200, response.text
    content = response.json()
    subtotal = product.price_cents * 2
    assert content["subtotal_cents"] == subtotal
    assert content["discount_cents"] == subtotal * 25 // 100
    assert content["total_cents"] == subtotal - subtotal * 25 // 100
    assert content["coupon"]["code"] == shop["coupons"]["percent"].code


def test_amount_coupon_is_clamped_to_the_subtotal(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    add_item(client, superuser_token_headers, product.id, 1)
    response = client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"]["amount"].code},
    )

    assert response.status_code == 200
    content = response.json()
    assert content["discount_cents"] == product.price_cents
    assert content["total_cents"] == 0


def test_unknown_coupon_returns_400(
    client: TestClient, superuser_token_headers: dict[str, str], shop: dict[str, Any]
) -> None:
    response = client.post(
        COUPON_URL, headers=superuser_token_headers, json={"code": "NOPE"}
    )

    assert response.status_code == 400


@pytest.mark.parametrize("state", ["expired", "future", "exhausted"])
def test_unusable_coupons_return_409(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    state: str,
) -> None:
    response = client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"][state].code},
    )

    assert response.status_code == 409


def test_applying_a_coupon_is_idempotent_and_replaces_another(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    percent = shop["coupons"]["percent"].code
    amount = shop["coupons"]["amount"].code

    first = client.post(
        COUPON_URL, headers=superuser_token_headers, json={"code": percent}
    ).json()
    again = client.post(
        COUPON_URL, headers=superuser_token_headers, json={"code": percent}
    ).json()
    replaced = client.post(
        COUPON_URL, headers=superuser_token_headers, json={"code": amount}
    ).json()

    assert first["coupon"]["code"] == percent
    assert again["coupon"]["code"] == percent
    assert again["discount_cents"] == first["discount_cents"]
    assert replaced["coupon"]["code"] == amount


def test_cart_operations_never_reserve_a_coupon_use(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    coupon = shop["coupons"]["exhausted"]
    assert used_count(db, coupon) == 1

    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"]["percent"].code},
    )
    client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"]["percent"].code},
    )
    client.delete(COUPON_URL, headers=superuser_token_headers)
    client.get(CART_URL, headers=superuser_token_headers)

    for state_coupon in shop["coupons"].values():
        assert used_count(db, state_coupon) == (
            1 if state_coupon is coupon else 0
        )


def test_removing_the_coupon_restores_the_subtotal(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    add_item(client, superuser_token_headers, product.id, 1)
    client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"]["percent"].code},
    )

    response = client.delete(COUPON_URL, headers=superuser_token_headers)

    assert response.status_code == 200
    content = response.json()
    assert content["coupon"] is None
    assert content["discount_cents"] == 0
    assert content["total_cents"] == product.price_cents


def test_discount_follows_quantity_changes(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    cart = add_item(client, superuser_token_headers, product.id, 1).json()
    client.post(
        COUPON_URL,
        headers=superuser_token_headers,
        json={"code": shop["coupons"]["percent"].code},
    )

    patched = client.patch(
        f"{ITEMS_URL}/{cart['items'][0]['id']}",
        headers=superuser_token_headers,
        json={"quantity": 4},
    ).json()

    assert patched["subtotal_cents"] == product.price_cents * 4
    assert patched["discount_cents"] == product.price_cents * 4 * 25 // 100


def test_cart_requires_authentication(client: TestClient) -> None:
    assert client.get(CART_URL).status_code == 401
    assert client.post(ITEMS_URL, json={"product_id": str(uuid.uuid4())}).status_code == 401
    assert client.post(COUPON_URL, json={"code": "ANY"}).status_code == 401
