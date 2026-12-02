"""Database-level tests for the Phase 2 shop tables (P2.1/P2.2)."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.catalog.models import Category, Product
from app.core.db import engine
from app.models import User
from app.shop.models import Address, Cart, CartItem, Coupon


@pytest.fixture()
def env(db: Session) -> Generator[dict[str, Any]]:
    """A user, a category, a product and room for shop rows."""
    suffix = uuid.uuid4().hex[:8]
    user = User(email=f"shop-{suffix}@example.com", hashed_password="x")
    category = Category(name="Test", slug=f"test-{suffix}")
    db.add(user)
    db.add(category)
    db.flush()
    product = Product(
        name="Test product",
        slug=f"test-product-{suffix}",
        description="For shop model tests.",
        price_cents=1000,
        stock_qty=5,
        category_id=category.id,
    )
    db.add(product)
    db.commit()

    try:
        yield {"user": user, "category": category, "product": product}
    finally:
        db.exec(delete(CartItem))
        db.exec(delete(Cart))
        db.exec(delete(Address))
        db.exec(delete(Coupon))
        db.commit()
        db.exec(delete(Product).where(col(Product.id) == product.id))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.exec(delete(User).where(col(User.id) == user.id))
        db.commit()


def make_coupon(
    db: Session, code: str | None = None, **overrides: Any
) -> Coupon:
    values: dict[str, Any] = {
        "code": code or f"C{uuid.uuid4().hex[:8].upper()}",
        "discount_type": "percent",
        "percent_off": 10,
    }
    values.update(overrides)
    coupon = Coupon(**values)
    db.add(coupon)
    db.commit()
    db.refresh(coupon)
    return coupon


def test_new_tables_and_constraints_exist() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"address", "coupon", "cart", "cart_item"} <= tables

    cart_indexes = {index["name"]: index for index in inspector.get_indexes("cart")}
    assert cart_indexes["ix_cart_open_per_user"]["unique"] is True

    item_indexes = {
        index["name"]: index for index in inspector.get_indexes("cart_item")
    }
    assert item_indexes["uq_cart_item_cart_product"]["unique"] is True

    item_checks = {
        check["name"]
        for check in inspector.get_check_constraints("cart_item")
    }
    assert "ck_cart_item_quantity" in item_checks

    coupon_checks = {
        check["name"] for check in inspector.get_check_constraints("coupon")
    }
    assert {
        "ck_coupon_discount_kind",
        "ck_coupon_percent_range",
        "ck_coupon_amount_positive",
        "ck_coupon_used_count_non_negative",
        "ck_coupon_max_uses_positive",
    } <= coupon_checks


def test_only_one_open_cart_per_user(
    db: Session, env: dict[str, Any]
) -> None:
    db.add(Cart(user_id=env["user"].id))
    db.commit()

    db.add(Cart(user_id=env["user"].id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    checked_out = Cart(user_id=env["user"].id, status="checked_out")
    db.add(checked_out)
    db.commit()
    assert checked_out.id is not None


def test_cart_item_quantity_is_bounded(db: Session, env: dict[str, Any]) -> None:
    cart = Cart(user_id=env["user"].id)
    db.add(cart)
    db.commit()

    db.add(CartItem(cart_id=cart.id, product_id=env["product"].id, quantity=0))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(CartItem(cart_id=cart.id, product_id=env["product"].id, quantity=100))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_cart_item_is_unique_per_product(
    db: Session, env: dict[str, Any]
) -> None:
    cart = Cart(user_id=env["user"].id)
    db.add(cart)
    db.commit()
    db.add(CartItem(cart_id=cart.id, product_id=env["product"].id, quantity=1))
    db.commit()

    db.add(CartItem(cart_id=cart.id, product_id=env["product"].id, quantity=2))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_coupon_discount_kind_is_exclusive(db: Session) -> None:
    with pytest.raises(IntegrityError):
        make_coupon(db, discount_type="percent", percent_off=10, amount_off_cents=500)
    db.rollback()

    with pytest.raises(IntegrityError):
        make_coupon(db, discount_type="percent", percent_off=None)
    db.rollback()


@pytest.mark.parametrize(
    "overrides",
    [
        {"discount_type": "amount", "percent_off": None, "amount_off_cents": 0},
        {"discount_type": "percent", "percent_off": 0},
        {"discount_type": "percent", "percent_off": 101},
        {"discount_type": "percent", "percent_off": 10, "used_count": -1},
        {"discount_type": "percent", "percent_off": 10, "max_uses": 0},
    ],
)
def test_coupon_check_constraints(db: Session, overrides: dict[str, Any]) -> None:
    with pytest.raises(IntegrityError):
        make_coupon(db, **overrides)
    db.rollback()


def test_coupon_code_is_unique(db: Session) -> None:
    make_coupon(db, code="SPRING10")

    with pytest.raises(IntegrityError):
        make_coupon(db, code="SPRING10")
    db.rollback()


def test_address_country_must_be_uppercase_iso(
    db: Session, env: dict[str, Any]
) -> None:
    db.add(
        Address(
            user_id=env["user"].id,
            full_name="Test Person",
            line1="Keizersgracht 1",
            city="Amsterdam",
            postal_code="1015 CJ",
            country="nl",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_a_coupon_used_by_a_cart_cannot_be_deleted(
    db: Session, env: dict[str, Any]
) -> None:
    coupon = make_coupon(db)
    db.add(Cart(user_id=env["user"].id, coupon_id=coupon.id))
    db.commit()

    with pytest.raises(IntegrityError):
        db.exec(delete(Coupon).where(col(Coupon.id) == coupon.id))
        db.commit()
    db.rollback()

    assert db.exec(select(Coupon).where(col(Coupon.id) == coupon.id)).first()


def test_deleting_a_user_cascades_addresses_and_carts(
    db: Session, env: dict[str, Any]
) -> None:
    user = env["user"]
    db.add(
        Address(
            user_id=user.id,
            full_name="Test Person",
            line1="Keizersgracht 1",
            city="Amsterdam",
            postal_code="1015 CJ",
        )
    )
    cart = Cart(user_id=user.id)
    db.add(cart)
    db.commit()
    db.add(CartItem(cart_id=cart.id, product_id=env["product"].id, quantity=2))
    db.commit()
    address_id = db.exec(
        select(Address.id).where(col(Address.user_id) == user.id)
    ).one()
    cart_id = cart.id

    db.delete(user)
    db.commit()

    assert db.get(Address, address_id) is None
    assert db.get(Cart, cart_id) is None


def test_timestamps_are_timezone_aware(db: Session, env: dict[str, Any]) -> None:
    coupon = make_coupon(db)
    moved = Coupon(
        code=f"C{uuid.uuid4().hex[:8].upper()}",
        discount_type="amount",
        amount_off_cents=500,
        valid_until=datetime.now(UTC),
    )
    db.add(moved)
    db.commit()
    db.refresh(moved)

    assert coupon.created_at.tzinfo is not None
    assert moved.valid_until is not None
    assert moved.valid_until.tzinfo is not None
