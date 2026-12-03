"""The review table's database-level invariants (P5.1)."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete

from app.catalog.models import Category, Product
from app.models import User
from app.orders.models import Order, OrderItem
from app.reviews.models import Review


def _fixtures(session: Session) -> tuple[User, Product, OrderItem]:
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"review-model-{suffix}@example.com",
        hashed_password="not-used",
        full_name="Model Tester",
    )
    category = Category(name="Review models", slug=f"review-models-{suffix}")
    session.add_all([user, category])
    session.flush()
    product = Product(
        name="Review model product",
        slug=f"review-model-product-{suffix}",
        description="For model tests.",
        price_cents=1000,
        stock_qty=5,
        category_id=category.id,
    )
    session.add(product)
    session.flush()
    order = Order(
        user_id=user.id,
        status="delivered",
        subtotal_cents=1000,
        total_cents=1000,
        shipping_full_name="Model Tester",
        shipping_line1="Keizersgracht 1",
        shipping_city="Amsterdam",
        shipping_postal_code="1015 CJ",
        shipping_country="NL",
        idempotency_key=suffix,
    )
    session.add(order)
    session.flush()
    item = OrderItem(
        order_id=order.id,
        product_id=product.id,
        name=product.name,
        unit_price_cents=1000,
        quantity=1,
    )
    session.add(item)
    session.commit()
    return user, product, item


def _cleanup(session: Session, user: User, product: Product) -> None:
    session.exec(delete(Review))
    session.exec(delete(OrderItem))
    session.exec(delete(Order))
    session.commit()
    session.exec(delete(Product).where(col(Product.id) == product.id))
    session.commit()
    session.exec(delete(Category).where(col(Category.name) == "Review models"))
    session.commit()
    session.exec(delete(User).where(col(User.id) == user.id))
    session.commit()


def test_one_review_per_order_item_is_a_database_constraint(db: Session) -> None:
    user, product, item = _fixtures(db)
    try:
        db.add(
            Review(
                order_item_id=item.id,
                product_id=product.id,
                user_id=user.id,
                rating=5,
                body="First review.",
            )
        )
        db.commit()

        db.add(
            Review(
                order_item_id=item.id,
                product_id=product.id,
                user_id=user.id,
                rating=1,
                body="Second review for the same purchase.",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        _cleanup(db, user, product)


def test_the_rating_and_body_are_checked_by_the_database(db: Session) -> None:
    user, product, item = _fixtures(db)
    try:
        db.add(
            Review(
                order_item_id=item.id,
                product_id=product.id,
                user_id=user.id,
                rating=6,
                body="Out of range.",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            Review(
                order_item_id=item.id,
                product_id=product.id,
                user_id=user.id,
                rating=4,
                body="",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        _cleanup(db, user, product)


def test_a_hidden_review_must_record_a_reason(db: Session) -> None:
    user, product, item = _fixtures(db)
    from datetime import UTC, datetime

    try:
        db.add(
            Review(
                order_item_id=item.id,
                product_id=product.id,
                user_id=user.id,
                rating=3,
                body="Hidden without a reason.",
                hidden_at=datetime.now(UTC),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        _cleanup(db, user, product)
