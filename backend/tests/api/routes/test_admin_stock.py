"""Tests for the admin stock adjustment endpoint and the stock ledger (P1.4)."""

import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlmodel import Session, col, delete, select

from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.core.db import engine
from app.main import app

ADMIN_URL = f"{settings.API_V1_STR}/admin"


@pytest.fixture()
def product(db: Session) -> Generator[dict[str, Any]]:
    """A category and one product with stock 10, removed after the test.

    Plain ids are captured before the commit and used for teardown, because the
    ORM instances expire on commit and an API delete would make attribute
    access raise ``ObjectDeletedError``.
    """
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Brewers", slug=f"brewers-{suffix}")
    db.add(category)
    db.flush()
    item = Product(
        name="Chemex",
        slug=f"chemex-{suffix}",
        description="Pour over brewer.",
        price_cents=3990,
        stock_qty=10,
        category_id=category.id,
    )
    db.add(item)
    db.flush()
    product_id = item.id
    category_id = category.id
    db.commit()

    try:
        yield {
            "product_id": product_id,
            "category_id": category_id,
            "suffix": suffix,
        }
    finally:
        drop_catalogue_rows(db, product_id, category_id)


def drop_catalogue_rows(
    db: Session, product_id: uuid.UUID, category_id: uuid.UUID
) -> None:
    """Delete movements, then the product, then the category (FK order)."""
    db.exec(
        delete(StockMovement).where(col(StockMovement.product_id) == product_id)
    )
    db.commit()
    db.exec(delete(Product).where(col(Product.id) == product_id))
    db.commit()
    db.exec(delete(Category).where(col(Category.id) == category_id))
    db.commit()


def stock_url(product_id: uuid.UUID) -> str:
    return f"{ADMIN_URL}/products/{product_id}/stock"


def fresh_stock(db: Session, product_id: uuid.UUID) -> int:
    db.expire_all()
    item = db.get(Product, product_id)
    assert item is not None
    return item.stock_qty


def movements(db: Session, product_id: uuid.UUID) -> list[StockMovement]:
    db.expire_all()
    statement = select(StockMovement).where(
        col(StockMovement.product_id) == product_id
    )
    return list(db.exec(statement).all())


def adjust(
    client: TestClient,
    headers: dict[str, str],
    product_id: uuid.UUID,
    delta: int,
    **overrides: Any,
) -> Any:
    payload: dict[str, Any] = {"delta": delta}
    payload.update(overrides)
    return client.post(stock_url(product_id), headers=headers, json=payload)


def test_anonymous_calls_are_rejected(
    client: TestClient, product: dict[str, Any]
) -> None:
    response = client.post(
        stock_url(product["product_id"]), json={"delta": 1}
    )

    assert response.status_code == 401


def test_non_superusers_are_rejected(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    product: dict[str, Any],
    db: Session,
) -> None:
    product_id = product["product_id"]

    response = adjust(client, normal_user_token_headers, product_id, 5)

    assert response.status_code == 403
    assert fresh_stock(db, product_id) == 10
    assert movements(db, product_id) == []


def test_increase_updates_stock_and_writes_a_movement(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
    db: Session,
) -> None:
    product_id = product["product_id"]

    response = adjust(client, superuser_token_headers, product_id, 5)

    assert response.status_code == 201, response.text
    content = response.json()
    assert content["product_id"] == str(product_id)
    assert content["stock_qty"] == 15
    assert set(content["movement"]) == {
        "id",
        "product_id",
        "delta",
        "reason",
        "order_id",
        "created_at",
    }

    assert fresh_stock(db, product_id) == 15
    rows = movements(db, product_id)
    assert len(rows) == 1
    assert rows[0].delta == 5
    assert rows[0].reason == "manual_adjustment"
    assert rows[0].order_id is None
    assert rows[0].created_at is not None


def test_decrease_is_recorded_with_a_negative_delta(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
    db: Session,
) -> None:
    product_id = product["product_id"]

    response = adjust(client, superuser_token_headers, product_id, -4)

    assert response.status_code == 201
    assert response.json()["stock_qty"] == 6
    assert fresh_stock(db, product_id) == 6
    assert [row.delta for row in movements(db, product_id)] == [-4]


def test_adjustment_down_to_zero_is_allowed(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
    db: Session,
) -> None:
    product_id = product["product_id"]

    response = adjust(client, superuser_token_headers, product_id, -10)

    assert response.status_code == 201
    assert response.json()["stock_qty"] == 0
    assert fresh_stock(db, product_id) == 0


def test_adjustment_below_zero_is_refused_and_writes_nothing(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
    db: Session,
) -> None:
    product_id = product["product_id"]

    response = adjust(client, superuser_token_headers, product_id, -11)

    assert response.status_code == 409
    assert "negative" in response.json()["detail"]
    assert fresh_stock(db, product_id) == 10
    assert movements(db, product_id) == []


@pytest.mark.parametrize(
    "payload",
    [
        {"delta": 0},
        {"delta": 1.5},
        {"delta": 1_000_001},
        {"delta": -1_000_001},
        {"delta": 1, "reason": "gift"},
        {},
    ],
)
def test_invalid_payloads_are_rejected(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
    payload: dict[str, Any],
) -> None:
    response = client.post(
        stock_url(product["product_id"]),
        headers=superuser_token_headers,
        json=payload,
    )

    assert response.status_code == 422


def test_unknown_product_returns_404(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = adjust(client, superuser_token_headers, uuid.uuid4(), 1)

    assert response.status_code == 404


def test_ledger_table_is_append_only_in_shape() -> None:
    inspector = inspect(engine)

    columns = {
        column["name"] for column in inspector.get_columns("stock_movement")
    }
    assert columns == {
        "id",
        "product_id",
        "delta",
        "reason",
        "order_id",
        "created_at",
    }
    assert "updated_at" not in columns

    checks = {
        check["name"]
        for check in inspector.get_check_constraints("stock_movement")
    }
    assert "ck_stock_movement_delta_non_zero" in checks

    foreign_keys = inspector.get_foreign_keys("stock_movement")
    assert any(
        fk["referred_table"] == "product"
        and fk["constrained_columns"] == ["product_id"]
        and (fk.get("options") or {}).get("ondelete") == "RESTRICT"
        for fk in foreign_keys
    )


def test_ledger_exposes_no_mutation_routes(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
) -> None:
    url = stock_url(product["product_id"])

    assert (
        client.put(url, headers=superuser_token_headers, json={"delta": 1})
        .status_code
        == 405
    )
    assert client.delete(url, headers=superuser_token_headers).status_code == 405

    schema = client.get(f"{settings.API_V1_STR}/openapi.json").json()
    path = schema["paths"][f"{settings.API_V1_STR}/admin/products/{{product_id}}/stock"]
    assert set(path) == {"post"}


def test_product_with_history_cannot_be_deleted(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
    db: Session,
) -> None:
    product_id = product["product_id"]
    adjust(client, superuser_token_headers, product_id, 1)

    response = client.delete(
        f"{ADMIN_URL}/products/{product_id}", headers=superuser_token_headers
    )

    assert response.status_code == 409
    db.expire_all()
    assert db.get(Product, product_id) is not None


def test_product_without_history_can_still_be_deleted(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    product: dict[str, Any],
) -> None:
    response = client.delete(
        f"{ADMIN_URL}/products/{product["product_id"]}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200


def test_concurrent_adjustments_cannot_go_below_zero(
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    """Two parallel -4 adjustments against stock 5: one wins, one conflicts."""
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Grinders", slug=f"grinders-{suffix}")
    db.add(category)
    db.flush()
    item = Product(
        name="Hand grinder",
        slug=f"grinder-{suffix}",
        description="Steel hand grinder.",
        price_cents=4500,
        stock_qty=5,
        category_id=category.id,
    )
    db.add(item)
    db.flush()
    product_id = item.id
    category_id = category.id
    db.commit()

    def request() -> int:
        # Each thread gets its own client/portal; the app and database are shared.
        with TestClient(app) as thread_client:
            response = adjust(
                thread_client, superuser_token_headers, product_id, -4
            )
            return response.status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(lambda _: request(), range(2)))

        assert statuses == [201, 409]
        assert fresh_stock(db, product_id) == 1
        assert len(movements(db, product_id)) == 1
    finally:
        drop_catalogue_rows(db, product_id, category_id)
