"""Database-level tests for the order tables and the payment foreign key."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.catalog.models import Category, Product
from app.core.db import engine
from app.models import User
from app.orders.models import Order, OrderItem
from app.payments.models import Payment


@pytest.fixture()
def env(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    user = User(email=f"order-{suffix}@example.com", hashed_password="x")
    category = Category(name="Order tests", slug=f"order-tests-{suffix}")
    db.add(user)
    db.add(category)
    db.flush()
    product = Product(
        name="Ordered product",
        slug=f"ordered-product-{suffix}",
        description="For order model tests.",
        price_cents=1890,
        stock_qty=10,
        category_id=category.id,
    )
    db.add(product)
    db.commit()

    try:
        yield {"user": user, "category": category, "product": product}
    finally:
        db.exec(delete(Payment))
        db.exec(delete(OrderItem))
        db.exec(delete(Order))
        db.commit()
        db.exec(delete(Product).where(col(Product.id) == product.id))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.exec(delete(User).where(col(User.id) == user.id))
        db.commit()


def make_order(db: Session, env: dict[str, Any], **overrides: Any) -> Order:
    values: dict[str, Any] = {
        "user_id": env["user"].id,
        "status": "pending",
        "subtotal_cents": 1890,
        "discount_cents": 0,
        "shipping_cents": 495,
        "total_cents": 2385,
        "shipping_full_name": "Sanne de Vries",
        "shipping_line1": "Keizersgracht 1",
        "shipping_city": "Amsterdam",
        "shipping_postal_code": "1015 CJ",
        "shipping_country": "NL",
        "idempotency_key": f"key-{uuid.uuid4().hex[:12]}",
    }
    values.update(overrides)
    order = Order(**values)
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def make_item(
    db: Session, order: Order, env: dict[str, Any], **overrides: Any
) -> OrderItem:
    values: dict[str, Any] = {
        "order_id": order.id,
        "product_id": env["product"].id,
        "name": "Ordered product",
        "unit_price_cents": 1890,
        "quantity": 1,
    }
    values.update(overrides)
    item = OrderItem(**values)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def test_order_tables_and_columns_exist() -> None:
    inspector = inspect(engine)
    assert {"order", "order_item"} <= set(inspector.get_table_names())

    order_columns = {column["name"] for column in inspector.get_columns("order")}
    assert {
        "id",
        "user_id",
        "status",
        "subtotal_cents",
        "discount_cents",
        "shipping_cents",
        "total_cents",
        "coupon_id",
        "shipping_full_name",
        "shipping_line1",
        "shipping_line2",
        "shipping_city",
        "shipping_postal_code",
        "shipping_country",
        "idempotency_key",
        "created_at",
        "updated_at",
    } <= order_columns

    item_columns = {
        column["name"] for column in inspector.get_columns("order_item")
    }
    assert item_columns == {
        "id",
        "order_id",
        "product_id",
        "name",
        "unit_price_cents",
        "quantity",
        "created_at",
    }


def test_order_check_constraints_exist() -> None:
    checks = {
        check["name"] for check in inspect(engine).get_check_constraints("order")
    }
    assert {
        "ck_order_status",
        "ck_order_amounts_non_negative",
        "ck_order_discount_within_subtotal",
        "ck_order_total_matches_parts",
    } <= checks


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "archived"},
        {"total_cents": 9999},
        {"discount_cents": 5000, "total_cents": -3110},
        {"subtotal_cents": -1, "total_cents": 494},
    ],
)
def test_order_check_constraints_reject_bad_rows(
    db: Session, env: dict[str, Any], overrides: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        make_order(db, env, **overrides)
    db.rollback()


def test_idempotency_key_is_unique_per_user(
    db: Session, env: dict[str, Any]
) -> None:
    make_order(db, env, idempotency_key="same-key")

    with pytest.raises(IntegrityError):
        make_order(db, env, idempotency_key="same-key")
    db.rollback()


def test_two_users_may_share_an_idempotency_key(
    db: Session, env: dict[str, Any]
) -> None:
    other = User(email=f"other-{uuid.uuid4().hex[:8]}@example.com", hashed_password="x")
    db.add(other)
    db.commit()

    make_order(db, env, idempotency_key="shared-key")
    make_order(db, {"user": other}, idempotency_key="shared-key")

    assert (
        db.exec(
            select(Order).where(col(Order.idempotency_key) == "shared-key")
        ).all()
        != []
    )


def test_order_item_quantity_is_bounded(db: Session, env: dict[str, Any]) -> None:
    order = make_order(db, env)

    with pytest.raises(IntegrityError):
        make_item(db, order, env, quantity=0)
    db.rollback()

    with pytest.raises(IntegrityError):
        make_item(db, order, env, quantity=100)
    db.rollback()


def test_order_item_is_unique_per_product(
    db: Session, env: dict[str, Any]
) -> None:
    order = make_order(db, env)
    make_item(db, order, env)

    with pytest.raises(IntegrityError):
        make_item(db, order, env, quantity=2)
    db.rollback()


def test_order_items_are_deleted_with_their_order(
    db: Session, env: dict[str, Any]
) -> None:
    order = make_order(db, env)
    item = make_item(db, order, env)
    item_id = item.id

    db.delete(order)
    db.commit()

    assert db.get(OrderItem, item_id) is None


def test_payment_now_references_an_order() -> None:
    foreign_keys = inspect(engine).get_foreign_keys("payment")

    assert any(
        fk["referred_table"] == "order" for fk in foreign_keys
    )
