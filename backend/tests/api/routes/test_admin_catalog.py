"""Tests for the superuser-only admin catalogue endpoints (P1.3)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, func, select

from app.catalog.models import Category, Product
from app.core.config import settings

ADMIN_URL = f"{settings.API_V1_STR}/admin"
PUBLIC_URL = settings.API_V1_STR


@pytest.fixture()
def catalogue(db: Session) -> Generator[dict[str, Any]]:
    """A root category with one child, removed again after the test."""
    suffix = uuid.uuid4().hex[:8]
    root = Category(name="Coffee beans", slug=f"coffee-{suffix}")
    db.add(root)
    db.flush()
    child = Category(
        name="Espresso", slug=f"espresso-{suffix}", parent_id=root.id
    )
    db.add(child)
    db.commit()

    try:
        yield {"suffix": suffix, "root": root, "child": child}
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


def category_payload(
    suffix: str, slug: str | None = None, **overrides: Any
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": "Brewers",
        "slug": slug if slug is not None else f"brewers-{suffix}",
    }
    payload.update(overrides)
    return payload


def product_payload(
    suffix: str,
    category_id: uuid.UUID,
    slug: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": "Chemex",
        "slug": slug if slug is not None else f"chemex-{suffix}",
        "description": "Pour over brewer.",
        "price_cents": 3990,
        "stock_qty": 4,
        "category_id": str(category_id),
    }
    payload.update(overrides)
    return payload


def create_category(
    client: TestClient,
    headers: dict[str, str],
    suffix: str,
    slug: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    response = client.post(
        f"{ADMIN_URL}/categories",
        headers=headers,
        json=category_payload(suffix, slug, **overrides),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_product(
    client: TestClient,
    headers: dict[str, str],
    suffix: str,
    category_id: uuid.UUID,
    slug: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    response = client.post(
        f"{ADMIN_URL}/products",
        headers=headers,
        json=product_payload(suffix, category_id, slug, **overrides),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_anonymous_calls_are_rejected(client: TestClient) -> None:
    response = client.post(
        f"{ADMIN_URL}/categories", json={"name": "Brewers", "slug": "brewers"}
    )

    assert response.status_code == 401


def test_non_superusers_are_rejected(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    suffix = catalogue["suffix"]

    create_response = client.post(
        f"{ADMIN_URL}/categories",
        headers=normal_user_token_headers,
        json=category_payload(suffix),
    )
    update_response = client.put(
        f"{ADMIN_URL}/categories/{catalogue['child'].id}",
        headers=normal_user_token_headers,
        json={"name": "Nope"},
    )
    delete_response = client.delete(
        f"{ADMIN_URL}/products/{uuid.uuid4()}",
        headers=normal_user_token_headers,
    )

    assert create_response.status_code == 403
    assert update_response.status_code == 403
    assert delete_response.status_code == 403


def test_create_category_returns_admin_fields(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    content = create_category(
        client, superuser_token_headers, catalogue["suffix"]
    )

    assert content["slug"] == f"brewers-{catalogue['suffix']}"
    assert content["name"] == "Brewers"
    assert content["parent_id"] is None
    assert set(content) == {
        "id",
        "name",
        "slug",
        "parent_id",
        "created_at",
        "updated_at",
    }


def test_create_category_rejects_duplicate_slug(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
    db: Session,
) -> None:
    create_category(client, superuser_token_headers, catalogue["suffix"])

    response = client.post(
        f"{ADMIN_URL}/categories",
        headers=superuser_token_headers,
        json=category_payload(catalogue["suffix"]),
    )

    assert response.status_code == 409
    count = db.exec(
        select(func.count())
        .select_from(Category)
        .where(col(Category.slug) == f"brewers-{catalogue['suffix']}")
    ).one()
    assert count == 1


@pytest.mark.parametrize("slug", ["Coffee Beans", "coffee_beans", ""])
def test_create_category_rejects_invalid_slug(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
    slug: str,
) -> None:
    response = client.post(
        f"{ADMIN_URL}/categories",
        headers=superuser_token_headers,
        json=category_payload(catalogue["suffix"], slug=slug),
    )

    assert response.status_code == 422


def test_create_category_rejects_overlong_name(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.post(
        f"{ADMIN_URL}/categories",
        headers=superuser_token_headers,
        json=category_payload(catalogue["suffix"], name="x" * 121),
    )

    assert response.status_code == 422


def test_create_category_rejects_unknown_parent(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.post(
        f"{ADMIN_URL}/categories",
        headers=superuser_token_headers,
        json=category_payload(
            catalogue["suffix"], parent_id=str(uuid.uuid4())
        ),
    )

    assert response.status_code == 400


def test_create_category_rejects_second_nesting_level(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.post(
        f"{ADMIN_URL}/categories",
        headers=superuser_token_headers,
        json=category_payload(
            catalogue["suffix"], parent_id=str(catalogue["child"].id)
        ),
    )

    assert response.status_code == 400
    assert "nesting" in response.json()["detail"]


def test_update_category_changes_only_supplied_fields(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_category(
        client, superuser_token_headers, catalogue["suffix"]
    )

    response = client.put(
        f"{ADMIN_URL}/categories/{created['id']}",
        headers=superuser_token_headers,
        json={"name": "Brewing gear"},
    )

    assert response.status_code == 200
    content = response.json()
    assert content["name"] == "Brewing gear"
    assert content["slug"] == created["slug"]
    assert content["created_at"] == created["created_at"]
    assert content["updated_at"] >= created["updated_at"]


def test_update_category_rejects_self_parent(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_category(
        client, superuser_token_headers, catalogue["suffix"]
    )

    response = client.put(
        f"{ADMIN_URL}/categories/{created['id']}",
        headers=superuser_token_headers,
        json={"parent_id": created["id"]},
    )

    assert response.status_code == 400


def test_update_category_rejects_unknown_parent(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.put(
        f"{ADMIN_URL}/categories/{catalogue['child'].id}",
        headers=superuser_token_headers,
        json={"parent_id": str(uuid.uuid4())},
    )

    assert response.status_code == 400


def test_update_category_rejects_second_nesting_level(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.put(
        f"{ADMIN_URL}/categories/{catalogue['root'].id}",
        headers=superuser_token_headers,
        json={"parent_id": str(catalogue["child"].id)},
    )

    assert response.status_code == 400


def test_update_category_with_children_cannot_gain_a_parent(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    other = create_category(
        client, superuser_token_headers, catalogue["suffix"], slug=f"other-{catalogue['suffix']}"
    )

    response = client.put(
        f"{ADMIN_URL}/categories/{catalogue['root'].id}",
        headers=superuser_token_headers,
        json={"parent_id": other["id"]},
    )

    assert response.status_code == 400
    assert "children" in response.json()["detail"]


def test_update_category_rejects_slug_collision(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    first = create_category(
        client, superuser_token_headers, catalogue["suffix"], slug=f"first-{catalogue['suffix']}"
    )
    second = create_category(
        client, superuser_token_headers, catalogue["suffix"], slug=f"second-{catalogue['suffix']}"
    )

    response = client.put(
        f"{ADMIN_URL}/categories/{second['id']}",
        headers=superuser_token_headers,
        json={"slug": first["slug"]},
    )

    assert response.status_code == 409


def test_update_category_unknown_id(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.put(
        f"{ADMIN_URL}/categories/{uuid.uuid4()}",
        headers=superuser_token_headers,
        json={"name": "Nowhere"},
    )

    assert response.status_code == 404


def test_delete_category_removes_it(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_category(
        client, superuser_token_headers, catalogue["suffix"]
    )

    response = client.delete(
        f"{ADMIN_URL}/categories/{created['id']}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Category deleted successfully"
    listing = client.get(f"{PUBLIC_URL}/categories").json()
    assert created["slug"] not in {row["slug"] for row in listing["data"]}


def test_delete_category_is_blocked_by_products(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
    db: Session,
) -> None:
    create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.delete(
        f"{ADMIN_URL}/categories/{catalogue['root'].id}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 409
    assert "product(s)" in response.json()["detail"]
    product_count = db.exec(
        select(func.count())
        .select_from(Product)
        .where(col(Product.category_id) == catalogue["root"].id)
    ).one()
    assert product_count == 1
    assert db.get(Category, catalogue["root"].id) is not None


def test_delete_category_is_blocked_by_children(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.delete(
        f"{ADMIN_URL}/categories/{catalogue['root'].id}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 409
    assert "Child categories" in response.json()["detail"]


def test_delete_category_unknown_id(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.delete(
        f"{ADMIN_URL}/categories/{uuid.uuid4()}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 404


def test_create_product_returns_admin_fields_and_defaults(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    payload = product_payload(catalogue["suffix"], catalogue["root"].id)
    payload.pop("stock_qty")

    response = client.post(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        json=payload,
    )

    assert response.status_code == 201, response.text
    content = response.json()
    assert content["is_active"] is True
    assert content["currency"] == "EUR"
    assert content["stock_qty"] == 0
    assert content["category_id"] == str(catalogue["root"].id)
    assert set(content) == {
        "id",
        "name",
        "slug",
        "description",
        "price_cents",
        "currency",
        "stock_qty",
        "is_active",
        "image_url",
        "category_id",
        "created_at",
        "updated_at",
    }


def test_create_product_rejects_unknown_category(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    response = client.post(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        json=product_payload(catalogue["suffix"], uuid.uuid4()),
    )

    assert response.status_code == 400


def test_create_product_rejects_duplicate_slug(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.post(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        json=product_payload(catalogue["suffix"], catalogue["root"].id),
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "overrides",
    [
        {"price_cents": -1},
        {"stock_qty": -1},
        {"currency": "USD"},
        {"slug": "Not A Slug"},
        {"name": "x" * 201},
        {"image_url": "https://example.com/" + "a" * 500},
    ],
)
def test_create_product_rejects_invalid_values(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
    overrides: dict[str, Any],
) -> None:
    response = client.post(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        json=product_payload(
            catalogue["suffix"], catalogue["root"].id, **overrides
        ),
    )

    assert response.status_code == 422


def test_update_product_is_partial(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"name": "Chemex 6-cup"},
    )

    assert response.status_code == 200
    content = response.json()
    assert content["name"] == "Chemex 6-cup"
    assert content["slug"] == created["slug"]
    assert content["price_cents"] == created["price_cents"]
    assert content["stock_qty"] == created["stock_qty"]
    assert content["created_at"] == created["created_at"]
    assert content["updated_at"] >= created["updated_at"]


def test_update_product_can_change_category(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"category_id": str(catalogue["child"].id)},
    )

    assert response.status_code == 200
    assert response.json()["category_id"] == str(catalogue["child"].id)


def test_update_product_rejects_unknown_category(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"category_id": str(uuid.uuid4())},
    )

    assert response.status_code == 400


def test_update_product_rejects_null_category(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"category_id": None},
    )

    assert response.status_code == 400


def test_update_product_accepts_its_own_slug(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    response = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"slug": created["slug"], "price_cents": 3490},
    )

    assert response.status_code == 200
    assert response.json()["price_cents"] == 3490


def test_update_product_rejects_slug_collision(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    first = create_product(
        client,
        superuser_token_headers,
        catalogue["suffix"],
        catalogue["root"].id,
        slug=f"first-{catalogue['suffix']}",
    )
    second = create_product(
        client,
        superuser_token_headers,
        catalogue["suffix"],
        catalogue["root"].id,
        slug=f"second-{catalogue['suffix']}",
    )

    response = client.put(
        f"{ADMIN_URL}/products/{second['id']}",
        headers=superuser_token_headers,
        json={"slug": first["slug"]},
    )

    assert response.status_code == 409


def test_update_product_unknown_id(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.put(
        f"{ADMIN_URL}/products/{uuid.uuid4()}",
        headers=superuser_token_headers,
        json={"name": "Nowhere"},
    )

    assert response.status_code == 404


def test_delete_product_removes_it_from_the_public_catalogue(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )
    assert client.get(f"{PUBLIC_URL}/products/{created['slug']}").status_code == 200

    response = client.delete(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Product deleted successfully"
    assert client.get(f"{PUBLIC_URL}/products/{created['slug']}").status_code == 404


def test_delete_product_unknown_id(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.delete(
        f"{ADMIN_URL}/products/{uuid.uuid4()}",
        headers=superuser_token_headers,
    )

    assert response.status_code == 404


def test_created_product_appears_publicly(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    detail = client.get(f"{PUBLIC_URL}/products/{created['slug']}")
    listing = client.get(f"{PUBLIC_URL}/products", params={"limit": 100})

    assert detail.status_code == 200
    assert detail.json()["slug"] == created["slug"]
    assert "is_active" not in detail.json()
    assert created["slug"] in {row["slug"] for row in listing.json()["data"]}


def test_deactivating_a_product_hides_it_publicly(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    created = create_product(
        client, superuser_token_headers, catalogue["suffix"], catalogue["root"].id
    )

    deactivate = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"is_active": False},
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["is_active"] is False
    assert client.get(f"{PUBLIC_URL}/products/{created['slug']}").status_code == 404

    reactivate = client.put(
        f"{ADMIN_URL}/products/{created['id']}",
        headers=superuser_token_headers,
        json={"is_active": True},
    )
    assert reactivate.status_code == 200
    assert client.get(f"{PUBLIC_URL}/products/{created['slug']}").status_code == 200


def test_admin_product_list_requires_authentication(client: TestClient) -> None:
    response = client.get(f"{ADMIN_URL}/products")

    assert response.status_code == 401


def test_admin_product_list_rejects_non_superusers(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
) -> None:
    response = client.get(
        f"{ADMIN_URL}/products", headers=normal_user_token_headers
    )

    assert response.status_code == 403


def test_admin_product_list_includes_inactive_products(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    suffix = catalogue["suffix"]
    active = create_product(
        client,
        superuser_token_headers,
        suffix,
        catalogue["root"].id,
        slug=f"alpha-{suffix}",
        name="Alpha brewer",
    )
    inactive = create_product(
        client,
        superuser_token_headers,
        suffix,
        catalogue["root"].id,
        slug=f"bravo-{suffix}",
        name="Bravo brewer",
    )
    client.put(
        f"{ADMIN_URL}/products/{inactive['id']}",
        headers=superuser_token_headers,
        json={"is_active": False},
    )

    response = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"limit": 100},
    )

    assert response.status_code == 200
    content = response.json()
    slugs = {row["slug"] for row in content["data"]}
    assert {active["slug"], inactive["slug"]} <= slugs
    assert content["count"] >= 2
    row = next(item for item in content["data"] if item["slug"] == inactive["slug"])
    assert row["is_active"] is False
    assert set(row) == {
        "id",
        "name",
        "slug",
        "description",
        "price_cents",
        "currency",
        "stock_qty",
        "is_active",
        "image_url",
        "category_id",
        "created_at",
        "updated_at",
    }


def test_admin_product_list_filters_by_active_state(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    suffix = catalogue["suffix"]
    active = create_product(
        client,
        superuser_token_headers,
        suffix,
        catalogue["root"].id,
        slug=f"charlie-{suffix}",
        name="Charlie brewer",
    )
    inactive = create_product(
        client,
        superuser_token_headers,
        suffix,
        catalogue["root"].id,
        slug=f"delta-{suffix}",
        name="Delta brewer",
    )
    client.put(
        f"{ADMIN_URL}/products/{inactive['id']}",
        headers=superuser_token_headers,
        json={"is_active": False},
    )

    only_active = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"is_active": True, "limit": 100},
    ).json()
    only_inactive = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"is_active": False, "limit": 100},
    ).json()

    active_slugs = {row["slug"] for row in only_active["data"]}
    inactive_slugs = {row["slug"] for row in only_inactive["data"]}

    assert active["slug"] in active_slugs
    assert inactive["slug"] not in active_slugs
    assert inactive["slug"] in inactive_slugs
    assert active["slug"] not in inactive_slugs
    assert all(row["is_active"] for row in only_active["data"])
    assert all(not row["is_active"] for row in only_inactive["data"])


def test_admin_product_list_paginates_while_count_stays_filtered(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    suffix = catalogue["suffix"]
    for index in range(3):
        create_product(
            client,
            superuser_token_headers,
            suffix,
            catalogue["root"].id,
            slug=f"page-{index}-{suffix}",
            name=f"Paged product {index}",
        )

    first_page = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"limit": 1},
    ).json()
    second_page = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"limit": 1, "skip": 1},
    ).json()
    beyond = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"limit": 1, "skip": 10_000},
    ).json()

    assert len(first_page["data"]) == 1
    assert len(second_page["data"]) == 1
    assert first_page["data"][0]["id"] != second_page["data"][0]["id"]
    assert first_page["count"] == second_page["count"] == beyond["count"]
    assert beyond["data"] == []


def test_admin_product_list_orders_by_name(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    catalogue: dict[str, Any],
) -> None:
    suffix = catalogue["suffix"]
    names = ["Zulu grinder", "Alpha kettle", "Mike scale"]
    for index, name in enumerate(names):
        create_product(
            client,
            superuser_token_headers,
            suffix,
            catalogue["root"].id,
            slug=f"order-{index}-{suffix}",
            name=name,
        )

    content = client.get(
        f"{ADMIN_URL}/products",
        headers=superuser_token_headers,
        params={"limit": 100},
    ).json()

    returned = [row["name"] for row in content["data"]]
    assert returned == sorted(returned)


def test_admin_product_list_rejects_invalid_pagination(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    for params in ({"limit": 0}, {"limit": 101}, {"skip": -1}):
        response = client.get(
            f"{ADMIN_URL}/products",
            headers=superuser_token_headers,
            params=params,
        )
        assert response.status_code == 422
