"""The opt-in demo dataset and its contained reset (P5.3)."""

import uuid
from collections.abc import Generator

import pytest
from sqlmodel import Session, col, delete, func, select

from app.audit.models import AuditLog
from app.catalog.models import Product, StockMovement
from app.models import User
from app.orders.models import Order
from app.outbox.models import OutboxEvent
from app.payments.models import Payment
from app.reviews.models import Review
from app.shop.models import Coupon
from scripts.seed import seed_catalogue
from scripts.seed_demo import (
    DEMO_EMAIL,
    DEMO_ORDER_KEYS,
    is_demo_target,
    reset_demo,
    seed_demo,
)


@pytest.fixture(autouse=True)
def demo_is_clean(db: Session) -> Generator[None]:
    reset_demo(db)
    try:
        yield
    finally:
        reset_demo(db)


@pytest.fixture()
def catalogue(db: Session) -> Generator[dict[str, object]]:
    seed_catalogue(db)
    try:
        yield {}
    finally:
        db.rollback()


def seeded_stock(db: Session) -> dict[uuid.UUID, int]:
    return {product.id: product.stock_qty for product in db.exec(select(Product)).all()}


def test_the_guard_accepts_only_disposable_or_named_databases() -> None:
    assert is_demo_target("postgresql+psycopg://u:p@localhost:5432/app_test_x")
    assert is_demo_target("postgresql+psycopg://u:p@localhost:5432/app_demo")
    assert not is_demo_target("postgresql+psycopg://u:p@localhost:5432/app")


def test_the_demo_is_built_by_the_real_flow_and_labelled(
    db: Session, catalogue: dict[str, object]
) -> None:
    before = seeded_stock(db)
    report = seed_demo(db)

    assert (
        report.delivered_orders,
        report.refunded_orders,
        report.cancelled_orders,
    ) == (
        1,
        1,
        1,
    )
    assert report.reviews == 2

    user = db.exec(select(User).where(col(User.email) == DEMO_EMAIL)).one()
    orders = db.exec(select(Order).where(col(Order.user_id) == user.id)).all()
    assert {order.idempotency_key for order in orders} == set(DEMO_ORDER_KEYS)

    reviews = db.exec(select(Review).where(col(Review.user_id) == user.id)).all()
    assert len(reviews) == 2
    assert all(review.body.startswith("[demo]") for review in reviews)
    assert all(review.rating == 5 for review in reviews)

    # The real flow reserved stock: each demo order consumed one unit.
    after = seeded_stock(db)
    consumed = [
        product_id for product_id in after if after[product_id] != before[product_id]
    ]
    assert consumed
    assert all(before[pid] - after[pid] == 1 for pid in consumed)

    # A second run is a no-op because the deterministic keys exist.
    again = seed_demo(db)
    assert (again.delivered_orders, again.refunded_orders, again.cancelled_orders) == (
        0,
        0,
        0,
    )


def test_reset_restocks_and_leaves_no_orphans(
    db: Session, catalogue: dict[str, object]
) -> None:
    seeded = seeded_stock(db)
    hand_user = User(
        email=f"hand-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="not-used",
        full_name="Hand Made",
    )
    db.add(hand_user)
    db.commit()

    actorless_before = db.exec(
        select(func.count())
        .select_from(AuditLog)
        .where(col(AuditLog.actor_user_id).is_(None))
    ).one()
    seed_demo(db)
    compensations_before = db.exec(
        select(func.count())
        .select_from(StockMovement)
        .where(col(StockMovement.reason) == "demo_reset")
    ).one()
    demo = db.exec(select(User).where(col(User.email) == DEMO_EMAIL)).one()
    order_ids = list(
        db.exec(select(Order.id).where(col(Order.user_id) == demo.id)).all()
    )
    review_ids = list(
        db.exec(select(Review.id).where(col(Review.user_id) == demo.id)).all()
    )
    entity_ids = [*order_ids, *review_ids]

    report = reset_demo(db)

    assert report.removed_orders == 3
    assert report.removed_reviews == 2
    assert report.restocked_units >= 2
    # R1: the catalogue is exactly as seeded again, with demo_reset movements.
    assert seeded_stock(db) == seeded
    compensations_after = db.exec(
        select(func.count())
        .select_from(StockMovement)
        .where(col(StockMovement.reason) == "demo_reset")
    ).one()
    assert compensations_after - compensations_before == report.restocked_units
    # R2: no orphan audit/outbox rows for the deleted entities, and the
    # actor-less count is back where it started (order_paid has no actor).
    assert (
        db.exec(
            select(func.count())
            .select_from(AuditLog)
            .where(col(AuditLog.entity_id).in_(entity_ids))
        ).one()
        == 0
    )
    assert (
        db.exec(
            select(func.count())
            .select_from(OutboxEvent)
            .where(col(OutboxEvent.entity_id).in_(entity_ids))
        ).one()
        == 0
    )
    assert (
        db.exec(
            select(func.count())
            .select_from(AuditLog)
            .where(col(AuditLog.actor_user_id).is_(None))
        ).one()
        == actorless_before
    )
    # The demo user is gone; the hand-made user survives.
    assert db.exec(select(User).where(col(User.email) == DEMO_EMAIL)).first() is None
    assert db.get(User, hand_user.id) is not None
    db.exec(delete(User).where(col(User.id) == hand_user.id))
    db.commit()


def test_a_partial_demo_set_requires_a_reset(
    db: Session, catalogue: dict[str, object]
) -> None:
    seed_demo(db)
    user = db.exec(select(User).where(col(User.email) == DEMO_EMAIL)).one()
    orders = db.exec(select(Order).where(col(Order.user_id) == user.id)).all()
    # Remove an order; the demo buys before cancelling, so its payment row
    # must go first (the FK is RESTRICT).
    cancelled = next(
        order for order in orders if order.idempotency_key == "demo-cancelled"
    )
    db.exec(delete(AuditLog).where(col(AuditLog.entity_id) == cancelled.id))
    db.exec(delete(OutboxEvent).where(col(OutboxEvent.entity_id) == cancelled.id))
    db.exec(delete(Payment).where(col(Payment.order_id) == cancelled.id))
    db.exec(delete(Order).where(col(Order.id) == cancelled.id))
    db.commit()

    with pytest.raises(SystemExit):
        seed_demo(db)

    reset_demo(db)


def test_the_demo_refuses_when_the_catalogue_lacks_three_in_stock_products(
    db: Session, catalogue: dict[str, object]
) -> None:
    reset_demo(db)
    products = db.exec(select(Product).order_by(col(Product.slug))).all()
    for product in products[2:]:
        product.stock_qty = 0
        db.add(product)
    db.commit()

    try:
        with pytest.raises(SystemExit):
            seed_demo(db)
    finally:
        for product in products[2:]:
            product.stock_qty = 10
            db.add(product)
        db.commit()
        for coupon in db.exec(select(Coupon)).all():
            db.add(coupon)
        db.commit()
