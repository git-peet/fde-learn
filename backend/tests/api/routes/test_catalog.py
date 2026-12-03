"""Tests for the public catalogue read endpoints (P1.2)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete

from app.catalog.models import Category, Product
from app.core.config import settings

API = settings.API_V1_STR

PUBLIC_PRODUCT_FIELDS = {
    "id",
    "name",
    "slug",
    "description",
    "price_cents",
    "currency",
    "stock_qty",
    "image_url",
    "category_id",
    "created_at",
}

PUBLIC_CATEGORY_FIELDS = {"id", "name", "slug", "parent_id"}


@pytest.fixture()
def catalog(db: Session) -> Generator[dict[str, Any]]:
    """A committed catalogue fixture, removed again after the test.

    The rows are committed because the endpoints read through their own
    session; conftest only cleans Item/User, so this fixture drops its own
    products and then its own categories (products first, because the foreign
    key is ON DELETE RESTRICT).
    """
    suffix = uuid.uuid4().hex[:8]

    coffee = Category(name="Coffee beans", slug=f"coffee-{suffix}")
    db.add(coffee)
    db.flush()
    espresso = Category(name="Espresso", slug=f"espresso-{suffix}", parent_id=coffee.id)
    brewers = Category(name="Brewers", slug=f"brewers-{suffix}")
    db.add_all([espresso, brewers])
    db.flush()

    guji = Product(
        name="Ethiopia Guji",
        slug=f"guji-{suffix}",
        description="Washed Ethiopian coffee.",
        price_cents=1890,
        stock_qty=24,
        category_id=coffee.id,
    )
    huila = Product(
        name="Colombia Huila",
        slug=f"huila-{suffix}",
        description="Chocolate notes, medium roast.",
        price_cents=990,
        stock_qty=0,
        category_id=coffee.id,
    )
    blend = Product(
        name="Espresso Blend",
        slug=f"blend-{suffix}",
        description="Dark roast for espresso.",
        price_cents=1590,
        stock_qty=5,
        category_id=espresso.id,
    )
    grinder = Product(
        name="Hand Grinder",
        slug=f"grinder-{suffix}",
        description="Steel hand grinder.",
        price_cents=4500,
        stock_qty=3,
        category_id=brewers.id,
    )
    retired = Product(
        name="Retired Coffee",
        slug=f"retired-{suffix}",
        description="No longer sold.",
        price_cents=1200,
        stock_qty=10,
        category_id=coffee.id,
        is_active=False,
    )
    db.add_all([guji, huila, blend, grinder, retired])
    db.commit()

    try:
        yield {
            "suffix": suffix,
            "coffee": coffee,
            "espresso": espresso,
            "brewers": brewers,
            "guji": guji,
            "huila": huila,
            "blend": blend,
            "grinder": grinder,
            "retired": retired,
        }
    finally:
        db.exec(delete(Product).where(col(Product.slug).like(f"%-{suffix}")))
        db.commit()
        db.exec(
            delete(Category).where(
                col(Category.slug).like(f"%-{suffix}"),
                col(Category.parent_id).is_not(None),
            )
        )
        db.commit()
        db.exec(delete(Category).where(col(Category.slug).like(f"%-{suffix}")))
        db.commit()


def _products(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get(f"{settings.API_V1_STR}/products", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _slugs(payload: dict[str, Any]) -> list[str]:
    return [item["slug"] for item in payload["data"]]


def test_categories_are_listed_in_name_order(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    response = client.get(f"{settings.API_V1_STR}/categories")
    assert response.status_code == 200

    content = response.json()
    names = [category["name"] for category in content["data"]]
    assert names == sorted(names)
    assert content["count"] == 3
    assert {category["slug"] for category in content["data"]} == {
        catalog["coffee"].slug,
        catalog["espresso"].slug,
        catalog["brewers"].slug,
    }

    child = next(
        category
        for category in content["data"]
        if category["slug"] == catalog["espresso"].slug
    )
    assert child["parent_id"] == str(catalog["coffee"].id)
    assert set(content["data"][0]) == PUBLIC_CATEGORY_FIELDS


def test_products_list_only_active_entries_with_public_fields(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    content = _products(client, limit=100)

    assert content["count"] == 4
    assert catalog["retired"].slug not in _slugs(content)
    assert set(content["data"][0]) == PUBLIC_PRODUCT_FIELDS


def test_category_filter_returns_only_that_category(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    content = _products(client, category=catalog["coffee"].slug, limit=100)

    assert set(_slugs(content)) == {catalog["guji"].slug, catalog["huila"].slug}
    assert content["count"] == 2


def test_unknown_category_returns_an_empty_page(client: TestClient) -> None:
    content = _products(client, category="no-such-category")

    assert content["data"] == []
    assert content["count"] == 0


def test_price_range_is_inclusive(client: TestClient, catalog: dict[str, Any]) -> None:
    content = _products(client, min_price_cents=1000, max_price_cents=1890, limit=100)

    assert set(_slugs(content)) == {catalog["guji"].slug, catalog["blend"].slug}
    assert content["count"] == 2


def test_open_ended_price_range(client: TestClient, catalog: dict[str, Any]) -> None:
    content = _products(client, min_price_cents=2000, limit=100)

    assert set(_slugs(content)) == {catalog["grinder"].slug}
    assert content["count"] == 1


def test_inverted_price_range_is_rejected(client: TestClient) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/products",
        params={"min_price_cents": 5000, "max_price_cents": 1000},
    )

    assert response.status_code == 422
    assert "min_price_cents" in response.json()["detail"]


def test_negative_price_bound_is_rejected(client: TestClient) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/products", params={"min_price_cents": -1}
    )

    assert response.status_code == 422


def test_in_stock_filters_on_availability(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    in_stock = _products(client, in_stock=True, limit=100)
    assert set(_slugs(in_stock)) == {
        catalog["guji"].slug,
        catalog["blend"].slug,
        catalog["grinder"].slug,
    }

    out_of_stock = _products(client, in_stock=False, limit=100)
    assert set(_slugs(out_of_stock)) == {catalog["huila"].slug}

    everything = _products(client, limit=100)
    assert everything["count"] == 4


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("guji", "guji"),
        ("GUJI", "guji"),
        ("chocolate", "huila"),
    ],
)
def test_text_search_is_case_insensitive_across_name_and_description(
    client: TestClient, catalog: dict[str, Any], term: str, expected: str
) -> None:
    content = _products(client, q=term, limit=100)

    assert _slugs(content) == [catalog[expected].slug]
    assert content["count"] == 1


@pytest.mark.parametrize("term", ["%", "_", "%%"])
def test_text_search_escapes_like_metacharacters(client: TestClient, term: str) -> None:
    content = _products(client, q=term, limit=100)

    assert content["data"] == []
    assert content["count"] == 0


def test_blank_search_does_not_filter(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    assert _products(client, q="   ", limit=100)["count"] == 4


def test_sort_price_ascending(client: TestClient) -> None:
    content = _products(client, sort="price_asc", limit=100)
    prices = [item["price_cents"] for item in content["data"]]

    assert prices == sorted(prices)


def test_sort_price_descending(client: TestClient) -> None:
    content = _products(client, sort="price_desc", limit=100)
    prices = [item["price_cents"] for item in content["data"]]

    assert prices == sorted(prices, reverse=True)


def test_sort_name_ascending(client: TestClient) -> None:
    content = _products(client, sort="name_asc", limit=100)
    names = [item["name"] for item in content["data"]]

    assert names == sorted(names)


def test_sort_newest_is_the_default(client: TestClient) -> None:
    default = _products(client, limit=100)
    newest = _products(client, sort="newest", limit=100)
    created = [item["created_at"] for item in newest["data"]]

    assert _slugs(default) == _slugs(newest)
    assert created == sorted(created, reverse=True)


@pytest.mark.parametrize("sort", ["newest", "price_asc", "price_desc", "name_asc"])
def test_sorts_are_deterministic(client: TestClient, sort: str) -> None:
    first = _products(client, sort=sort, limit=100)
    second = _products(client, sort=sort, limit=100)

    assert _slugs(first) == _slugs(second)


def test_invalid_sort_is_rejected(client: TestClient) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/products", params={"sort": "price_cents"}
    )

    assert response.status_code == 422


def test_pagination_reports_the_filtered_total(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    first_page = _products(client, limit=2, sort="price_asc")
    assert len(first_page["data"]) == 2
    assert first_page["count"] == 4

    last_page = _products(client, limit=2, skip=3, sort="price_asc")
    assert len(last_page["data"]) == 1
    assert last_page["count"] == 4

    beyond = _products(client, skip=10, limit=2)
    assert beyond["data"] == []
    assert beyond["count"] == 4


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"skip": -1},
    ],
)
def test_pagination_bounds_are_rejected(
    client: TestClient, params: dict[str, int]
) -> None:
    response = client.get(f"{settings.API_V1_STR}/products", params=params)

    assert response.status_code == 422


def test_product_detail_by_slug(client: TestClient, catalog: dict[str, Any]) -> None:
    response = client.get(f"{settings.API_V1_STR}/products/{catalog['guji'].slug}")

    assert response.status_code == 200
    content = response.json()
    assert content["slug"] == catalog["guji"].slug
    assert content["price_cents"] == 1890
    assert content["currency"] == "EUR"
    assert set(content) == PUBLIC_PRODUCT_FIELDS | {
        "rating_average",
        "review_count",
    }


def test_product_detail_unknown_slug_returns_404(client: TestClient) -> None:
    response = client.get(f"{settings.API_V1_STR}/products/does-not-exist")

    assert response.status_code == 404


def test_inactive_product_slug_returns_404(
    client: TestClient, catalog: dict[str, Any]
) -> None:
    response = client.get(f"{settings.API_V1_STR}/products/{catalog['retired'].slug}")

    assert response.status_code == 404


def test_the_product_list_keeps_its_contract_while_the_detail_carries_reviews(
    client: TestClient, db: Session, catalog: dict[str, Any]
) -> None:
    """The list uses ProductPublic; only the detail may claim review numbers."""
    listed = client.get(f"{API}/products")
    assert listed.status_code == 200, listed.text
    rows = listed.json()["data"]
    assert rows, "the fixture creates products"
    # The list contract must not pretend every product has zero reviews.
    assert all("review_count" not in row for row in rows)
    assert all("rating_average" not in row for row in rows)

    detail = client.get(f"{API}/products/{catalog['guji'].slug}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["review_count"] == 0
    assert body["rating_average"] is None
