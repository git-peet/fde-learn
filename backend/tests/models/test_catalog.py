"""Database-level tests for the catalogue models (P1.1).

These run against the migrated disposable database created by
``backend/scripts/test-isolated.sh``. Each test opens its own connection and
transaction and rolls it back, so no rows survive.

The point of these tests is that the *database* enforces the rules, not only
Pydantic: constraint violations are asserted with ``IntegrityError``, including
raw SQL inserts that deliberately bypass model validation.
"""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.catalog.models import Category, Product, ProductBase
from app.core.db import engine

INSERT_PRODUCT = text(
    """
    INSERT INTO product (
        id, name, slug, description, price_cents, currency, stock_qty,
        is_active, image_url, category_id
    ) VALUES (
        :id, :name, :slug, :description, :price_cents, :currency, :stock_qty,
        :is_active, NULL, :category_id
    )
    """
)


@pytest.fixture()
def session() -> Generator[Session]:
    """A session inside a transaction that is always rolled back."""
    connection = engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection)
    try:
        yield db_session
    finally:
        db_session.close()
        # A failed flush can already have rolled the transaction back.
        if transaction.is_active:
            transaction.rollback()
        connection.close()


def add_category(db_session: Session, slug: str = "coffee-beans") -> Category:
    category = Category(name="Coffee beans", slug=slug)
    db_session.add(category)
    db_session.flush()
    return category


def add_product(
    db_session: Session,
    category: Category,
    slug: str = "ethiopia-guji",
    flush: bool = True,
    **overrides: Any,
) -> Product:
    values: dict[str, Any] = {
        "name": "Ethiopia Guji",
        "slug": slug,
        "description": "Washed Ethiopian coffee, 250 g.",
        "price_cents": 1890,
        "stock_qty": 24,
        "category_id": category.id,
    }
    values.update(overrides)
    product = Product(**values)
    db_session.add(product)
    if flush:
        db_session.flush()
    return product


def insert_product_raw(db_session: Session, category_id: uuid.UUID, **overrides: Any) -> None:
    """Insert a product with raw SQL, bypassing model validation."""
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "name": "Raw product",
        "slug": f"raw-{uuid.uuid4().hex[:12]}",
        "description": "Inserted without the ORM.",
        "price_cents": 500,
        "currency": "EUR",
        "stock_qty": 1,
        "is_active": True,
        "category_id": category_id,
    }
    values.update(overrides)
    db_session.execute(INSERT_PRODUCT, values)


def test_tables_exist_with_expected_shape() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"category", "product"} <= tables

    category_columns = {c["name"]: c for c in inspector.get_columns("category")}
    product_columns = {c["name"]: c for c in inspector.get_columns("product")}

    assert str(category_columns["name"]["type"]) == "VARCHAR(120)"
    assert str(category_columns["slug"]["type"]) == "VARCHAR(120)"
    assert category_columns["parent_id"]["nullable"] is True
    assert category_columns["created_at"]["nullable"] is False
    assert category_columns["updated_at"]["nullable"] is False

    assert str(product_columns["description"]["type"]) == "TEXT"
    assert str(product_columns["image_url"]["type"]) == "VARCHAR(500)"
    assert str(product_columns["currency"]["type"]) == "VARCHAR(3)"
    assert product_columns["price_cents"]["nullable"] is False
    assert product_columns["stock_qty"]["nullable"] is False
    assert product_columns["category_id"]["nullable"] is False


def test_constraints_and_indexes_are_registered() -> None:
    inspector = inspect(engine)

    check_names = {c["name"] for c in inspector.get_check_constraints("product")}
    assert {
        "ck_product_price_cents_non_negative",
        "ck_product_stock_qty_non_negative",
        "ck_product_currency_eur",
    } <= check_names

    product_fks = inspector.get_foreign_keys("product")
    assert any(
        fk["referred_table"] == "category"
        and fk["constrained_columns"] == ["category_id"]
        and (fk.get("options") or {}).get("ondelete") == "RESTRICT"
        for fk in product_fks
    )

    category_fks = inspector.get_foreign_keys("category")
    assert any(
        fk["referred_table"] == "category"
        and fk["constrained_columns"] == ["parent_id"]
        for fk in category_fks
    )

    product_indexes = {i["name"]: i for i in inspector.get_indexes("product")}
    assert product_indexes["ix_product_slug"]["unique"] is True
    assert product_indexes["ix_product_name"]["unique"] is False
    assert product_indexes["ix_product_category_id"]["unique"] is False

    category_indexes = {i["name"]: i for i in inspector.get_indexes("category")}
    assert category_indexes["ix_category_slug"]["unique"] is True


def test_category_round_trip_sets_timestamps(session: Session) -> None:
    category = add_category(session)
    session.refresh(category)

    assert category.id is not None
    assert category.created_at is not None
    assert category.updated_at is not None
    assert category.created_at.tzinfo is not None


def test_category_parent_accepts_one_level(session: Session) -> None:
    parent = add_category(session, slug="brewers")
    child = Category(name="Pour over", slug="pour-over", parent_id=parent.id)
    session.add(child)
    session.flush()

    assert child.parent_id == parent.id


def test_duplicate_category_slug_is_rejected(session: Session) -> None:
    add_category(session, slug="grinders")
    session.add(Category(name="Grinders again", slug="grinders"))

    with pytest.raises(IntegrityError):
        session.flush()


def test_duplicate_product_slug_is_rejected(session: Session) -> None:
    category = add_category(session)
    add_product(session, category, slug="same-slug")
    add_product(session, category, slug="same-slug", name="Another coffee", flush=False)

    with pytest.raises(IntegrityError):
        session.flush()


def test_product_requires_an_existing_category(session: Session) -> None:
    session.add(
        Product(
            name="Orphan",
            slug="orphan",
            description="No such category.",
            price_cents=100,
            stock_qty=1,
            category_id=uuid.uuid4(),
        )
    )

    with pytest.raises(IntegrityError):
        session.flush()


def test_currency_defaults_to_eur(session: Session) -> None:
    category = add_category(session)
    product = add_product(session, category)
    session.refresh(product)

    assert product.currency == "EUR"


def test_relationship_round_trip(session: Session) -> None:
    category = add_category(session)
    product = add_product(session, category)
    session.refresh(product)

    assert product.category is not None
    assert product.category.id == category.id
    assert [p.id for p in category.products] == [product.id]


def test_table_models_skip_schema_bounds_so_database_checks_matter() -> None:
    """SQLModel table models do not enforce Field(ge=...)/min_length.

    The non-table schema base class does, so the API schemas planned for P1.2
    will reject bad input; until then the database CHECK constraints are the
    only guard, which is why they are tested directly below.
    """
    values: dict[str, Any] = {
        "name": "Negative",
        "slug": "negative",
        "description": "Invalid price.",
        "price_cents": -1,
        "stock_qty": 1,
        "category_id": uuid.uuid4(),
    }

    with pytest.raises(ValidationError):
        ProductBase(**values)

    Product(**values)  # accepted here, rejected by PostgreSQL


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"price_cents": -1}, "ck_product_price_cents_non_negative"),
        ({"stock_qty": -1}, "ck_product_stock_qty_non_negative"),
        ({"currency": "USD"}, "ck_product_currency_eur"),
    ],
)
def test_database_rejects_invalid_values(
    session: Session, overrides: dict[str, Any], expected: str
) -> None:
    category = add_category(session)

    with pytest.raises(IntegrityError) as error:
        insert_product_raw(session, category.id, **overrides)

    assert expected in str(error.value)


def test_category_with_products_cannot_be_deleted(session: Session) -> None:
    category = add_category(session)
    add_product(session, category)
    session.delete(category)

    with pytest.raises(IntegrityError):
        session.flush()
