"""Tests for the deterministic catalogue seed (P1.5).

The seed is exercised against the disposable database created by
``backend/scripts/test-isolated.sh``. Every test clears the seeded rows before
and after itself, so the rest of the suite always sees an empty catalogue.
"""

import re
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlmodel import Session, col, delete, func, select

from app.catalog.models import Category, Product, StockMovement
from app.catalog.schemas import SLUG_PATTERN
from app.shop.models import Cart, CartItem, Coupon
from scripts.seed import (
    CATEGORIES,
    COUPONS,
    MAX_DESCRIPTION_WORDS,
    MAX_PRICE_CENTS,
    MIN_DESCRIPTION_WORDS,
    MIN_PRICE_CENTS,
    OPENING_STOCK_REASON,
    PRODUCTS,
    SeedReport,
    build_catalogue,
    is_disposable_database,
    seed_catalogue,
)

SEEDED_COUPON_CODES = tuple(str(spec["code"]) for spec in COUPONS)
BACKEND_DIR = Path(__file__).resolve().parents[2]
CATEGORY_SLUGS = [slug for slug, _ in CATEGORIES]
PRODUCT_SLUGS = [spec.slug for spec in PRODUCTS]
EXPECTED_MOVEMENTS = sum(1 for spec in PRODUCTS if spec.stock_qty > 0)


def clear_seeded_rows(session: Session) -> None:
    """Delete seeded movements, then products, then categories."""
    product_ids = list(
        session.exec(
            select(Product.id).where(col(Product.slug).in_(PRODUCT_SLUGS))
        ).all()
    )
    if product_ids:
        session.exec(
            delete(StockMovement).where(col(StockMovement.product_id).in_(product_ids))
        )
        session.commit()
        session.exec(delete(Product).where(col(Product.id).in_(product_ids)))
        session.commit()
    session.exec(delete(Category).where(col(Category.slug).in_(CATEGORY_SLUGS)))
    session.commit()
    # Coupons are seeded too (P5.3), and a cart may reference one.
    session.exec(delete(CartItem))
    session.exec(delete(Cart))
    session.commit()
    session.exec(delete(Coupon).where(col(Coupon.code).in_(SEEDED_COUPON_CODES)))
    session.commit()


@pytest.fixture()
def catalogue_session(db: Session) -> Generator[Session]:
    clear_seeded_rows(db)
    try:
        yield db
    finally:
        clear_seeded_rows(db)


def seeded_counts(session: Session) -> tuple[int, int, int]:
    session.expire_all()
    categories = session.exec(
        select(func.count())
        .select_from(Category)
        .where(col(Category.slug).in_(CATEGORY_SLUGS))
    ).one()
    products = session.exec(
        select(func.count())
        .select_from(Product)
        .where(col(Product.slug).in_(PRODUCT_SLUGS))
    ).one()
    movements = session.exec(
        select(func.count())
        .select_from(StockMovement)
        .where(col(StockMovement.reason) == OPENING_STOCK_REASON)
    ).one()
    return categories, products, movements


def run_seed_cli() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/seed.py"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )


def test_payload_is_deterministic() -> None:
    assert build_catalogue() == build_catalogue()


def test_payload_shape_and_ranges() -> None:
    catalogue = build_catalogue()

    assert len(catalogue.categories) == 6
    assert len(catalogue.products) == 30

    category_slugs = {category.slug for category in catalogue.categories}
    assert category_slugs == set(CATEGORY_SLUGS)

    product_slugs = {product.slug for product in catalogue.products}
    assert len(product_slugs) == 30

    for product in catalogue.products:
        assert re.match(SLUG_PATTERN, product.slug)
        assert 1 <= len(product.name) <= 200
        assert product.category_slug in category_slugs
        assert MIN_PRICE_CENTS <= product.price_cents <= MAX_PRICE_CENTS
        assert 0 <= product.stock_qty <= 100

    prices = [product.price_cents for product in catalogue.products]
    assert MIN_PRICE_CENTS in prices
    assert MAX_PRICE_CENTS in prices

    stocks = [product.stock_qty for product in catalogue.products]
    assert stocks.count(0) == 3
    assert max(stocks) == 100


def test_descriptions_are_distinct_and_within_bounds() -> None:
    catalogue = build_catalogue()

    descriptions = [product.description for product in catalogue.products]
    assert len(set(descriptions)) == 30

    for product in catalogue.products:
        words = len(product.description.split())
        assert MIN_DESCRIPTION_WORDS <= words <= MAX_DESCRIPTION_WORDS, (
            f"{product.slug} has {words} words"
        )


def test_three_products_have_deliberately_incomplete_specs() -> None:
    catalogue = build_catalogue()

    incomplete = [product for product in catalogue.products if product.incomplete]
    assert len(incomplete) == 3
    for product in incomplete:
        assert "not published complete specifications" in product.description


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgresql+psycopg://postgres:secret@localhost:5432/app_test_123_456", True),
        ("postgresql+psycopg://postgres:secret@localhost:5432/app", False),
        ("postgresql+psycopg://postgres:secret@localhost:5432/appdb", False),
        ("postgresql+psycopg://postgres:secret@localhost:5432/postgres", False),
    ],
)
def test_disposable_database_guard(url: str, expected: bool) -> None:
    assert is_disposable_database(url) is expected


def test_first_run_seeds_the_catalogue(catalogue_session: Session) -> None:
    report = seed_catalogue(catalogue_session)

    assert report == SeedReport(
        created_categories=6,
        skipped_categories=0,
        created_products=30,
        skipped_products=0,
        created_movements=EXPECTED_MOVEMENTS,
        created_coupons=2,
        skipped_coupons=0,
    )
    assert seeded_counts(catalogue_session) == (6, 30, EXPECTED_MOVEMENTS)


def test_seeded_products_and_movements_match_the_payload(
    catalogue_session: Session,
) -> None:
    seed_catalogue(catalogue_session)
    catalogue_session.expire_all()

    product = catalogue_session.exec(
        select(Product).where(col(Product.slug) == "ethiopia-guji-natural-250g")
    ).one()
    assert product.currency == "EUR"
    assert product.stock_qty == 24
    assert product.is_active is True
    assert len(product.description.split()) >= MIN_DESCRIPTION_WORDS

    movement = catalogue_session.exec(
        select(StockMovement).where(col(StockMovement.product_id) == product.id)
    ).one()
    assert movement.delta == 24
    assert movement.reason == OPENING_STOCK_REASON
    assert movement.order_id is None

    zero_stock = catalogue_session.exec(
        select(Product).where(col(Product.slug) == "kenya-nyeri-aa-250g")
    ).one()
    assert zero_stock.stock_qty == 0
    assert (
        catalogue_session.exec(
            select(StockMovement).where(col(StockMovement.product_id) == zero_stock.id)
        ).first()
        is None
    )


def test_second_run_is_idempotent(catalogue_session: Session) -> None:
    first = seed_catalogue(catalogue_session)
    catalogue_session.expire_all()
    first_ids = {
        product.slug: product.id
        for product in catalogue_session.exec(
            select(Product).where(col(Product.slug).in_(PRODUCT_SLUGS))
        ).all()
    }

    second = seed_catalogue(catalogue_session)

    assert second.created_categories == 0
    assert second.created_products == 0
    assert second.created_movements == 0
    assert second.skipped_categories == 6
    assert second.skipped_products == 30
    assert second.created_coupons == 0
    assert second.skipped_coupons == 2
    assert first.created_movements == EXPECTED_MOVEMENTS

    catalogue_session.expire_all()
    second_ids = {
        product.slug: product.id
        for product in catalogue_session.exec(
            select(Product).where(col(Product.slug).in_(PRODUCT_SLUGS))
        ).all()
    }
    assert second_ids == first_ids
    assert seeded_counts(catalogue_session) == (6, 30, EXPECTED_MOVEMENTS)


def test_cli_seeds_and_then_reports_nothing_new(
    catalogue_session: Session,
) -> None:
    first = run_seed_cli()
    assert first.returncode == 0, first.stderr
    assert "categories created=6 skipped=0" in first.stdout
    assert "products created=30 skipped=0" in first.stdout
    assert "coupons created=2 skipped=0" in first.stdout
    assert f"movements created={EXPECTED_MOVEMENTS}" in first.stdout

    second = run_seed_cli()
    assert second.returncode == 0, second.stderr
    assert "products created=0 skipped=30" in second.stdout
    assert "coupons created=0 skipped=2" in second.stdout
    assert "movements created=0" in second.stdout

    assert seeded_counts(catalogue_session) == (6, 30, EXPECTED_MOVEMENTS)
