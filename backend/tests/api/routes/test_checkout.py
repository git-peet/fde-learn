"""Tests for POST /api/v1/checkout (P3.2)."""

import json
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.main import app
from app.models import User
from app.orders.checkout import begin_order
from app.orders.models import Order, OrderItem
from app.payments import get_payment_provider
from app.payments.base import PaymentProviderError
from app.payments.mock import SUCCESSFUL_TEST_CARD
from app.payments.models import Payment
from app.shop.models import Address, Cart, CartItem, Coupon

API = settings.API_V1_STR
CHECKOUT_URL = f"{API}/checkout"
CART_ITEMS_URL = f"{API}/cart/items"
COUPON_URL = f"{API}/cart/coupon"
ADDRESSES_URL = f"{API}/addresses"


class FailingProvider:
    """A provider whose create_payment always fails."""

    name = "mock"

    def create_payment(self, **kwargs: Any) -> Any:
        raise PaymentProviderError("declined by the test provider")

    def confirm(self, **kwargs: Any) -> Any:  # pragma: no cover - unused
        raise PaymentProviderError("not used")

    def refund_payment(self, **kwargs: Any) -> Any:  # pragma: no cover - unused
        raise PaymentProviderError("not used")


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Checkout tests", slug=f"checkout-tests-{suffix}")
    db.add(category)
    db.flush()

    beans = Product(
        name="Checkout beans",
        slug=f"checkout-beans-{suffix}",
        description="Beans for checkout tests.",
        price_cents=1890,
        stock_qty=5,
        category_id=category.id,
    )
    filters = Product(
        name="Checkout filters",
        slug=f"checkout-filters-{suffix}",
        description="Cheap filters for checkout tests.",
        price_cents=1000,
        stock_qty=5,
        category_id=category.id,
    )
    grinder = Product(
        name="Checkout grinder",
        slug=f"checkout-grinder-{suffix}",
        description="Pushes an order to the free-shipping threshold.",
        price_cents=5000,
        stock_qty=3,
        category_id=category.id,
    )
    coupon = Coupon(
        code=f"CHECKOUT{suffix}".upper(),
        discount_type="percent",
        percent_off=25,
        max_uses=10,
    )
    db.add_all([beans, filters, grinder, coupon])
    db.commit()
    for row in (beans, filters, grinder, coupon):
        db.refresh(row)

    try:
        yield {
            "beans": beans,
            "filters": filters,
            "grinder": grinder,
            "coupon": coupon,
            "category": category,
        }
    finally:
        # Order: payments -> order items -> orders -> stock movements -> products.
        db.exec(delete(Payment))
        db.exec(delete(OrderItem))
        db.exec(delete(Order))
        db.commit()
        db.exec(
            delete(StockMovement).where(
                col(StockMovement.product_id).in_([beans.id, filters.id, grinder.id])
            )
        )
        db.commit()
        db.exec(delete(CartItem))
        db.exec(delete(Cart))
        db.commit()
        db.exec(delete(Address))
        db.exec(delete(Coupon).where(col(Coupon.id) == coupon.id))
        db.commit()
        db.exec(
            delete(Product).where(
                col(Product.id).in_([beans.id, filters.id, grinder.id])
            )
        )
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.commit()


@pytest.fixture()
def failing_provider() -> Generator[None]:
    app.dependency_overrides[get_payment_provider] = lambda: FailingProvider()
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)


def make_address(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post(
        ADDRESSES_URL,
        headers=headers,
        json={
            "full_name": "Sanne de Vries",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def add_item(
    client: TestClient,
    headers: dict[str, str],
    product_id: uuid.UUID,
    quantity: int = 1,
) -> None:
    response = client.post(
        CART_ITEMS_URL,
        headers=headers,
        json={"product_id": str(product_id), "quantity": quantity},
    )
    assert response.status_code == 200, response.text


def apply_coupon(client: TestClient, headers: dict[str, str], code: str) -> None:
    response = client.post(COUPON_URL, headers=headers, json={"code": code})
    assert response.status_code == 200, response.text


def checkout(
    client: TestClient,
    headers: dict[str, str],
    address_id: str,
    key: str | None = None,
    card: str = SUCCESSFUL_TEST_CARD,
) -> Any:
    return client.post(
        CHECKOUT_URL,
        headers={**headers, "Idempotency-Key": key or uuid.uuid4().hex},
        json={"address_id": address_id, "payment_method": card},
    )


def stock_of(db: Session, product_id: uuid.UUID) -> int:
    db.expire_all()
    product = db.get(Product, product_id)
    assert product is not None
    return product.stock_qty


def movements(db: Session, product_id: uuid.UUID) -> list[StockMovement]:
    db.expire_all()
    return list(
        db.exec(
            select(StockMovement)
            .where(col(StockMovement.product_id) == product_id)
            .order_by(col(StockMovement.created_at))
        ).all()
    )


def payment_count(db: Session) -> int:
    db.expire_all()
    return db.exec(select(func.count()).select_from(Payment)).one()


def used_count(db: Session, coupon_id: uuid.UUID) -> int:
    db.expire_all()
    coupon = db.get(Coupon, coupon_id)
    assert coupon is not None
    return coupon.used_count


def test_checkout_creates_a_pending_order_and_a_payment(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    beans, filters = shop["beans"], shop["filters"]
    add_item(client, superuser_token_headers, beans.id, 2)
    add_item(client, superuser_token_headers, filters.id, 1)
    address_id = make_address(client, superuser_token_headers)

    response = checkout(client, superuser_token_headers, address_id)

    assert response.status_code == 201, response.text
    content = response.json()
    order = content["order"]
    assert order["status"] == "pending"
    assert order["subtotal_cents"] == 2 * 1890 + 1000
    assert order["shipping_cents"] == 495
    assert order["total_cents"] == 2 * 1890 + 1000 + 495
    assert order["shipping_address"]["city"] == "Amsterdam"
    assert {item["name"] for item in order["items"]} == {
        "Checkout beans",
        "Checkout filters",
    }
    assert content["payment"]["status"] == "pending"
    assert content["payment"]["reference"] == f"mockpay_{order['id']}"
    assert content["payment"]["amount_cents"] == order["total_cents"]

    assert stock_of(db, beans.id) == 3
    assert stock_of(db, filters.id) == 4
    assert [row.delta for row in movements(db, beans.id)] == [-2]
    assert movements(db, beans.id)[0].reason == "order_reserved"

    cart = client.get(f"{API}/cart", headers=superuser_token_headers).json()
    assert len(cart["items"]) == 2


def test_free_shipping_at_the_threshold(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["grinder"].id, 1)
    address_id = make_address(client, superuser_token_headers)

    content = checkout(client, superuser_token_headers, address_id).json()

    assert content["order"]["subtotal_cents"] == 5000
    assert content["order"]["shipping_cents"] == 0
    assert content["order"]["total_cents"] == 5000


def test_coupon_discount_is_applied_and_counted_once(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    coupon = shop["coupon"]
    add_item(client, superuser_token_headers, shop["grinder"].id, 1)
    apply_coupon(client, superuser_token_headers, coupon.code)
    address_id = make_address(client, superuser_token_headers)

    content = checkout(client, superuser_token_headers, address_id).json()

    assert content["order"]["discount_cents"] == 1250
    assert content["order"]["coupon_code"] == coupon.code
    # 5000 - 1250 = 3750 is below the threshold, so shipping is charged.
    assert content["order"]["shipping_cents"] == 495
    assert content["order"]["total_cents"] == 4245
    assert used_count(db, coupon.id) == 1


def test_discount_can_keep_free_shipping(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["grinder"].id, 2)
    apply_coupon(client, superuser_token_headers, shop["coupon"].code)
    address_id = make_address(client, superuser_token_headers)

    content = checkout(client, superuser_token_headers, address_id).json()

    assert content["order"]["subtotal_cents"] == 10_000
    assert content["order"]["discount_cents"] == 2500
    assert content["order"]["shipping_cents"] == 0
    assert content["order"]["total_cents"] == 7500


def test_same_idempotency_key_returns_the_same_order(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    address_id = make_address(client, superuser_token_headers)
    key = "same-key-1"

    first = checkout(client, superuser_token_headers, address_id, key=key)
    second = checkout(client, superuser_token_headers, address_id, key=key)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["order"]["id"] == second.json()["order"]["id"]
    assert stock_of(db, shop["beans"].id) == 4
    assert payment_count(db) == 1


def test_different_idempotency_keys_create_separate_orders(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    """The recorded duplicate-order risk: the cart stays open until P3.3."""

    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    address_id = make_address(client, superuser_token_headers)

    first = checkout(client, superuser_token_headers, address_id, key="key-a")
    second = checkout(client, superuser_token_headers, address_id, key="key-b")

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["order"]["id"] != second.json()["order"]["id"]
    assert stock_of(db, shop["beans"].id) == 3


def test_resume_after_crash_creates_one_payment(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    address_id = make_address(client, superuser_token_headers)
    key = "crash-key"

    user = db.exec(
        select(User).where(col(User.email) == settings.FIRST_SUPERUSER)
    ).one()
    order = begin_order(
        db,
        user_id=user.id,
        address_id=uuid.UUID(address_id),
        idempotency_key=key,
    )
    assert db.exec(select(func.count()).select_from(Order)).one() == 1

    response = checkout(client, superuser_token_headers, address_id, key=key)

    assert response.status_code == 200
    assert response.json()["order"]["id"] == str(order.id)
    assert db.exec(select(func.count()).select_from(Order)).one() == 1
    assert payment_count(db) == 1
    assert stock_of(db, shop["beans"].id) == 4


def test_provider_failure_cancels_and_releases(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    failing_provider: None,
) -> None:
    coupon = shop["coupon"]
    add_item(client, superuser_token_headers, shop["beans"].id, 2)
    apply_coupon(client, superuser_token_headers, coupon.code)
    address_id = make_address(client, superuser_token_headers)
    assert used_count(db, coupon.id) == 0

    response = checkout(client, superuser_token_headers, address_id)

    assert response.status_code == 502
    order = db.exec(select(Order)).one()
    assert order.status == "cancelled"
    assert stock_of(db, shop["beans"].id) == 5
    assert payment_count(db) == 0
    assert used_count(db, coupon.id) == 0
    movements_after = movements(db, shop["beans"].id)
    assert [row.delta for row in movements_after] == [-2, 2]
    assert movements_after[-1].reason == "order_cancelled"


def test_exhausted_coupon_is_refused(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    coupon = shop["coupon"]
    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    apply_coupon(client, superuser_token_headers, coupon.code)
    address_id = make_address(client, superuser_token_headers)

    coupon = db.get(Coupon, coupon.id)
    assert coupon is not None
    coupon.max_uses = 1
    coupon.used_count = 1
    db.add(coupon)
    db.commit()

    response = checkout(client, superuser_token_headers, address_id)

    assert response.status_code == 409
    assert db.exec(select(func.count()).select_from(Order)).one() == 0
    assert stock_of(db, shop["beans"].id) == 5
    assert used_count(db, coupon.id) == 1


def test_insufficient_stock_is_refused(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    add_item(client, superuser_token_headers, product.id, 3)
    address_id = make_address(client, superuser_token_headers)

    stored = db.get(Product, product.id)
    assert stored is not None
    stored.stock_qty = 2
    db.add(stored)
    db.commit()

    response = checkout(client, superuser_token_headers, address_id)

    assert response.status_code == 409
    assert db.exec(select(func.count()).select_from(Order)).one() == 0
    assert stock_of(db, product.id) == 2


def test_inactive_product_in_the_cart_is_refused(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    add_item(client, superuser_token_headers, product.id, 1)
    address_id = make_address(client, superuser_token_headers)

    stored = db.get(Product, product.id)
    assert stored is not None
    stored.is_active = False
    db.add(stored)
    db.commit()

    response = checkout(client, superuser_token_headers, address_id)

    assert response.status_code == 409
    assert db.exec(select(func.count()).select_from(Order)).one() == 0


def test_empty_cart_is_refused(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    address_id = make_address(client, superuser_token_headers)

    response = checkout(client, superuser_token_headers, address_id)

    assert response.status_code == 409


def test_missing_idempotency_key_is_rejected(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    address_id = make_address(client, superuser_token_headers)

    response = client.post(
        CHECKOUT_URL,
        headers=superuser_token_headers,
        json={"address_id": address_id, "payment_method": SUCCESSFUL_TEST_CARD},
    )

    assert response.status_code == 422


def test_unknown_address_is_rejected(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["beans"].id, 1)

    response = checkout(client, superuser_token_headers, str(uuid.uuid4()))

    assert response.status_code == 404


def test_another_users_address_is_rejected(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    add_item(client, superuser_token_headers, shop["beans"].id, 1)
    foreign_address = make_address(client, normal_user_token_headers)

    response = checkout(client, superuser_token_headers, foreign_address)

    assert response.status_code == 404


def test_checkout_requires_authentication(
    client: TestClient, shop: dict[str, Any]
) -> None:
    response = client.post(
        CHECKOUT_URL,
        headers={"Idempotency-Key": "anonymous"},
        json={"address_id": str(uuid.uuid4()), "payment_method": "x"},
    )

    assert response.status_code == 401


def test_concurrent_checkouts_for_the_last_item_yield_one_success(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    product = shop["beans"]
    stored = db.get(Product, product.id)
    assert stored is not None
    stored.stock_qty = 1
    db.add(stored)
    db.commit()

    add_item(client, superuser_token_headers, product.id, 1)
    add_item(client, normal_user_token_headers, product.id, 1)
    first_address = make_address(client, superuser_token_headers)
    second_address = make_address(client, normal_user_token_headers)

    def attempt(headers: dict[str, str], address_id: str) -> int:
        with TestClient(app) as thread_client:
            return checkout(thread_client, headers, address_id).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(
            pool.map(
                lambda args: attempt(*args),
                [
                    (superuser_token_headers, first_address),
                    (normal_user_token_headers, second_address),
                ],
            )
        )

    assert statuses == [201, 409]
    assert stock_of(db, product.id) == 0
    assert db.exec(select(func.count()).select_from(Order)).one() == 1
    assert (
        db.exec(
            select(func.count())
            .select_from(StockMovement)
            .where(col(StockMovement.product_id) == product.id)
        ).one()
        == 1
    )


def test_reading_the_cart_between_add_and_checkout_keeps_the_items(
    client: TestClient,
    db: Session,
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    """Reproduces the browser sequence that reported an empty cart at checkout."""
    add_item(client, normal_user_token_headers, shop["beans"].id)

    cart = client.get(f"{API}/cart", headers=normal_user_token_headers)
    assert cart.status_code == 200, cart.text
    assert [item["product_id"] for item in cart.json()["items"]] == [
        str(shop["beans"].id)
    ]

    address_id = make_address(client, normal_user_token_headers)
    response = checkout(client, normal_user_token_headers, address_id)

    assert response.status_code == 201, response.text


def test_a_cart_can_be_refilled_after_a_settled_order(
    client: TestClient,
    db: Session,
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    """The webhook closes and empties the cart; a new add must work again."""
    from app.payments.mock import MOCK_WEBHOOK_SECRET
    from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER, sign_payload

    add_item(client, normal_user_token_headers, shop["beans"].id)
    address_id = make_address(client, normal_user_token_headers)
    placed = checkout(client, normal_user_token_headers, address_id)
    assert placed.status_code == 201, placed.text

    reference = placed.json()["payment"]["reference"]
    body = json.dumps(
        {"event_id": f"evt_{uuid.uuid4().hex}", "payment_reference": reference}
    ).encode()
    settled = client.post(
        f"{API}/webhooks/payments",
        content=body,
        headers={
            "Content-Type": "application/json",
            WEBHOOK_SIGNATURE_HEADER: sign_payload(MOCK_WEBHOOK_SECRET, body),
        },
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["action"] == "paid"

    db.expire_all()
    reopened = client.get(f"{API}/cart", headers=normal_user_token_headers)
    assert reopened.json()["items"] == []

    add_item(client, normal_user_token_headers, shop["filters"].id)
    try:
        second = checkout(client, normal_user_token_headers, address_id)
        assert second.status_code == 201, second.text
    finally:
        # Leave no processed-event marker behind for tests that count them.
        from app.payments.models import ProcessedWebhookEvent

        db.exec(delete(ProcessedWebhookEvent))
        db.commit()
