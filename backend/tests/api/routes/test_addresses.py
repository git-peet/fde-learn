"""Tests for the owner-scoped address book (P2.1)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, delete

from app.core.config import settings
from app.shop.models import Address
from tests.utils.user import authentication_token_from_email

URL = f"{settings.API_V1_STR}/addresses"


@pytest.fixture()
def user_headers(
    client: TestClient, db: Session
) -> Generator[dict[str, dict[str, str]]]:
    """Two unrelated users. Their addresses are cleared afterwards."""
    suffix = uuid.uuid4().hex[:8]
    first = authentication_token_from_email(
        client=client, email=f"addr-a-{suffix}@example.com", db=db
    )
    second = authentication_token_from_email(
        client=client, email=f"addr-b-{suffix}@example.com", db=db
    )

    try:
        yield {"first": first, "second": second}
    finally:
        # No other test in the suite creates addresses.
        db.exec(delete(Address))
        db.commit()


def payload(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "full_name": "Sanne de Vries",
        "line1": "Keizersgracht 123",
        "city": "Amsterdam",
        "postal_code": "1015 CJ",
    }
    values.update(overrides)
    return values


def test_create_list_update_and_delete(
    client: TestClient, user_headers: dict[str, dict[str, str]]
) -> None:
    headers = user_headers["first"]

    created = client.post(URL, headers=headers, json=payload())
    assert created.status_code == 201, created.text
    address = created.json()
    assert address["country"] == "NL"
    assert address["line2"] is None
    assert set(address) == {
        "id",
        "full_name",
        "line1",
        "line2",
        "city",
        "postal_code",
        "country",
        "created_at",
        "updated_at",
    }

    listing = client.get(URL, headers=headers).json()
    assert listing["count"] == 1
    assert listing["data"][0]["id"] == address["id"]

    updated = client.put(
        f"{URL}/{address['id']}",
        headers=headers,
        json={"city": "Utrecht", "line2": "Floor 2"},
    )
    assert updated.status_code == 200
    assert updated.json()["city"] == "Utrecht"
    assert updated.json()["line2"] == "Floor 2"
    assert updated.json()["line1"] == address["line1"]
    assert updated.json()["created_at"] == address["created_at"]

    deleted = client.delete(f"{URL}/{address['id']}", headers=headers)
    assert deleted.status_code == 200
    assert client.get(URL, headers=headers).json()["count"] == 0


def test_lowercase_country_is_normalised(
    client: TestClient, user_headers: dict[str, dict[str, str]]
) -> None:
    created = client.post(
        URL, headers=user_headers["first"], json=payload(country="nl")
    )

    assert created.status_code == 201
    assert created.json()["country"] == "NL"


def test_addresses_are_owner_scoped(
    client: TestClient, user_headers: dict[str, dict[str, str]]
) -> None:
    first, second = user_headers["first"], user_headers["second"]
    address = client.post(URL, headers=first, json=payload()).json()

    assert client.get(URL, headers=second).json()["count"] == 0
    assert (
        client.put(
            f"{URL}/{address['id']}", headers=second, json={"city": "Nope"}
        ).status_code
        == 404
    )
    assert (
        client.delete(f"{URL}/{address['id']}", headers=second).status_code == 404
    )
    assert client.get(URL, headers=first).json()["count"] == 1


def test_unknown_address_returns_404(
    client: TestClient, user_headers: dict[str, dict[str, str]]
) -> None:
    headers = user_headers["first"]

    assert client.put(f"{URL}/{uuid.uuid4()}", headers=headers, json={"city": "X"}).status_code == 404
    assert client.delete(f"{URL}/{uuid.uuid4()}", headers=headers).status_code == 404


@pytest.mark.parametrize(
    "overrides",
    [
        {"full_name": ""},
        {"line1": "x" * 201},
        {"postal_code": ""},
        {"country": "NLD"},
        {"country": "1L"},
    ],
)
def test_invalid_addresses_are_rejected(
    client: TestClient,
    user_headers: dict[str, dict[str, str]],
    overrides: dict[str, Any],
) -> None:
    response = client.post(
        URL, headers=user_headers["first"], json=payload(**overrides)
    )

    assert response.status_code == 422


def test_missing_required_fields_are_rejected(
    client: TestClient, user_headers: dict[str, dict[str, str]]
) -> None:
    response = client.post(
        URL, headers=user_headers["first"], json={"full_name": "Sanne"}
    )

    assert response.status_code == 422


def test_addresses_require_authentication(client: TestClient) -> None:
    assert client.get(URL).status_code == 401
    assert client.post(URL, json=payload()).status_code == 401
