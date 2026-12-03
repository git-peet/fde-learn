"""Superuser-only audit and outbox event feeds (P4.4)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete

from app.audit.models import AuditLog
from app.audit.service import record_audit
from app.core.config import settings
from app.outbox.events import OUTBOX_ORDER_CREATED
from app.outbox.models import OutboxEvent
from app.outbox.service import record_outbox_event

API = settings.API_V1_STR
AUDIT_URL = f"{API}/admin/audit"
EVENTS_URL = f"{API}/admin/events"


@pytest.fixture()
def seeded(db: Session) -> Generator[dict[str, Any]]:
    order_id = uuid.uuid4()
    audit = record_audit(
        db,
        action=OUTBOX_ORDER_CREATED,
        entity="order",
        entity_id=order_id,
        data={"total_cents": 1890},
    )
    other = record_audit(
        db,
        action="manual_stock_adjustment",
        entity="product",
        entity_id=uuid.uuid4(),
        data={"delta": 2},
    )
    event = record_outbox_event(
        db,
        event_type=OUTBOX_ORDER_CREATED,
        entity="order",
        entity_id=order_id,
        payload={"order_id": str(order_id), "total_cents": 1890},
    )
    db.commit()
    for row in (audit, other, event):
        db.refresh(row)

    try:
        yield {"order_id": order_id, "audit": audit, "other": other, "event": event}
    finally:
        db.rollback()
        db.exec(delete(OutboxEvent))
        db.exec(delete(AuditLog))
        db.commit()


def test_the_feeds_require_authentication(client: TestClient) -> None:
    assert client.get(AUDIT_URL).status_code == 401
    assert client.get(EVENTS_URL).status_code == 401


def test_the_feeds_reject_a_non_superuser(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    assert client.get(AUDIT_URL, headers=normal_user_token_headers).status_code == 403
    assert client.get(EVENTS_URL, headers=normal_user_token_headers).status_code == 403


def test_the_audit_feed_filters_and_orders(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, Any],
) -> None:
    response = client.get(AUDIT_URL, headers=superuser_token_headers)
    assert response.status_code == 200, response.text
    rows = response.json()
    assert [row["action"] for row in rows][0] == "manual_stock_adjustment"

    by_entity = client.get(
        f"{AUDIT_URL}?entity=order", headers=superuser_token_headers
    ).json()
    assert [row["action"] for row in by_entity] == [OUTBOX_ORDER_CREATED]
    assert by_entity[0]["data"] == {"total_cents": 1890}

    by_order = client.get(
        f"{AUDIT_URL}?entity_id={seeded['order_id']}", headers=superuser_token_headers
    ).json()
    assert len(by_order) == 1

    by_action = client.get(
        f"{AUDIT_URL}?action=manual_stock_adjustment", headers=superuser_token_headers
    ).json()
    assert len(by_action) == 1

    limited = client.get(f"{AUDIT_URL}?limit=1", headers=superuser_token_headers).json()
    assert len(limited) == 1


def test_the_event_feed_filters_and_orders(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, Any],
) -> None:
    response = client.get(EVENTS_URL, headers=superuser_token_headers)
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["event_type"] == OUTBOX_ORDER_CREATED
    assert rows[0]["sequence"] is not None
    assert rows[0]["payload"]["order_id"] == str(seeded["order_id"])

    by_order = client.get(
        f"{EVENTS_URL}?entity_id={seeded['order_id']}",
        headers=superuser_token_headers,
    ).json()
    assert len(by_order) == 1

    none = client.get(
        f"{EVENTS_URL}?event_type=refund_approved", headers=superuser_token_headers
    ).json()
    assert none == []


def test_the_feeds_carry_no_secret_like_values(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, Any],
) -> None:
    for url in (AUDIT_URL, EVENTS_URL):
        body = client.get(url, headers=superuser_token_headers).text.lower()
        for marker in ("bearer", "sk_", "password", "secret", "token", "@"):
            assert marker not in body, (url, marker)


@pytest.mark.parametrize("url", [AUDIT_URL, EVENTS_URL])
def test_pagination_is_bounded(
    client: TestClient, superuser_token_headers: dict[str, str], url: str
) -> None:
    too_large = client.get(f"{url}?limit=1000", headers=superuser_token_headers)
    assert too_large.status_code == 422
