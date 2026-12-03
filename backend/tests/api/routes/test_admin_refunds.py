"""Admin refund decisions: the retryable approval saga and rejection (P4.5)."""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, select

from app.audit.models import AuditLog
from app.catalog.models import Category, Product, StockMovement
from app.core.config import settings
from app.main import app
from app.orders.models import Order, OrderItem
from app.outbox.models import OutboxEvent
from app.payments import get_payment_provider
from app.payments.base import (
    ConfirmationResult,
    PaymentProviderError,
    RefundResult,
    RefundStatus,
)
from app.payments.mock import SUCCESSFUL_TEST_CARD
from app.payments.models import Payment
from app.refunds.models import RefundRequest
from app.shop.models import Address, Cart, CartItem

API = settings.API_V1_STR
ADMIN_REFUNDS = f"{API}/admin/refund-requests"


class ScriptedRefundProvider:
    """Returns a scripted refund sequence and counts provider calls."""

    name = "mock"

    def __init__(self, statuses: list[RefundStatus]) -> None:
        self._statuses = list(statuses)
        self.calls = 0

    def refund_payment(
        self, *, payment_reference: str, refund_request_id: uuid.UUID
    ) -> RefundResult:
        self.calls += 1
        status = self._statuses.pop(0) if self._statuses else RefundStatus.SUCCEEDED
        if status is RefundStatus.UNKNOWN_PAYMENT:
            return RefundResult(status=status, payment_reference=payment_reference)
        return RefundResult(
            status=status,
            payment_reference=payment_reference,
            refund_reference=f"mockrefund_{refund_request_id}",
        )

    def create_payment(self, **kwargs: Any) -> Any:  # pragma: no cover - unused
        raise PaymentProviderError("not used")

    def confirm(self, **kwargs: Any) -> ConfirmationResult:  # pragma: no cover
        raise PaymentProviderError("not used")


class ExplodingProvider(ScriptedRefundProvider):
    def refund_payment(self, **kwargs: Any) -> RefundResult:
        raise PaymentProviderError("provider text must never be stored")


@pytest.fixture()
def shop(db: Session) -> Generator[dict[str, Any]]:
    suffix = uuid.uuid4().hex[:8]
    category = Category(name="Admin refund tests", slug=f"admin-refund-{suffix}")
    db.add(category)
    db.flush()
    product = Product(
        name="Admin refund beans",
        slug=f"admin-refund-beans-{suffix}",
        description="Product for admin refund tests.",
        price_cents=1890,
        stock_qty=20,
        category_id=category.id,
    )
    db.add(product)
    db.commit()
    db.refresh(product)

    try:
        yield {"product": product, "category": category}
    finally:
        db.rollback()
        db.exec(delete(RefundRequest))
        db.exec(delete(Payment))
        db.exec(delete(OrderItem))
        db.exec(delete(Order))
        db.commit()
        db.exec(delete(OutboxEvent))
        db.exec(delete(AuditLog))
        db.commit()
        db.exec(
            delete(StockMovement).where(col(StockMovement.product_id) == product.id)
        )
        db.commit()
        db.exec(delete(CartItem))
        db.exec(delete(Cart))
        db.commit()
        db.exec(delete(Address))
        db.commit()
        db.exec(delete(Product).where(col(Product.id) == product.id))
        db.commit()
        db.exec(delete(Category).where(col(Category.id) == category.id))
        db.commit()


def use_provider(provider: Any) -> None:
    app.dependency_overrides[get_payment_provider] = lambda: provider


@pytest.fixture()
def clear_provider() -> Generator[None]:
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)


def place_order(
    client: TestClient, headers: dict[str, str], product_id: uuid.UUID
) -> dict[str, Any]:
    added = client.post(
        f"{API}/cart/items",
        headers=headers,
        json={"product_id": str(product_id), "quantity": 1},
    )
    assert added.status_code == 200, added.text
    address = client.post(
        f"{API}/addresses",
        headers=headers,
        json={
            "full_name": "Sanne de Vries",
            "line1": "Keizersgracht 1",
            "city": "Amsterdam",
            "postal_code": "1015 CJ",
        },
    )
    assert address.status_code == 201, address.text
    response = client.post(
        f"{API}/checkout",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "address_id": address.json()["id"],
            "payment_method": SUCCESSFUL_TEST_CARD,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def prepare_request(
    client: TestClient,
    db: Session,
    headers: dict[str, str],
    product_id: uuid.UUID,
    *,
    status: str = "paid",
) -> dict[str, Any]:
    placed = place_order(client, headers, product_id)
    order_id = placed["order"]["id"]
    order = db.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.status = status
    db.add(order)
    payment = db.exec(select(Payment).where(col(Payment.order_id) == order.id)).one()
    payment.status = "succeeded"
    db.add(payment)
    db.commit()

    created = client.post(
        f"{API}/orders/{order_id}/refund-requests",
        headers=headers,
        json={"reason": "Please refund."},
    )
    assert created.status_code == 200, created.text
    return {"order_id": order_id, "request": created.json()}


def audits_for(db: Session, entity_id: str) -> list[AuditLog]:
    db.expire_all()
    return list(
        db.exec(
            select(AuditLog)
            .where(col(AuditLog.entity_id) == uuid.UUID(entity_id))
            .order_by(col(AuditLog.created_at))
        ).all()
    )


def events_for(db: Session, order_id: str) -> list[OutboxEvent]:
    db.expire_all()
    return list(
        db.exec(
            select(OutboxEvent)
            .where(col(OutboxEvent.entity_id) == uuid.UUID(order_id))
            .order_by(col(OutboxEvent.sequence))
        ).all()
    )


def test_approving_refunds_payment_and_order(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    clear_provider: None,
) -> None:
    provider = ScriptedRefundProvider([RefundStatus.SUCCEEDED])
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)
    use_provider(provider)

    response = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/approve",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    assert provider.calls == 1

    db.expire_all()
    order = db.get(Order, uuid.UUID(prepared["order_id"]))
    assert order is not None and order.status == "refunded"
    payment = db.exec(select(Payment).where(col(Payment.order_id) == order.id)).one()
    assert payment.status == "refunded"

    events = [
        e.event_type
        for e in events_for(db, prepared["order_id"])
        if e.event_type.startswith("refund_")
    ]
    assert events == ["refund_requested", "refund_approved"]
    actions = [row.action for row in audits_for(db, prepared["order_id"])]
    assert actions.count("refund_approved") == 1


def test_a_provider_failure_is_retryable(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    clear_provider: None,
) -> None:
    provider = ScriptedRefundProvider([RefundStatus.FAILED, RefundStatus.SUCCEEDED])
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)
    use_provider(provider)

    first = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/approve",
        headers=superuser_token_headers,
    )
    assert first.status_code == 502, first.text

    db.expire_all()
    request = db.get(RefundRequest, uuid.UUID(prepared["request"]["id"]))
    assert request is not None
    assert request.status == "approving"
    assert request.last_error == "refund_failed"
    order = db.get(Order, uuid.UUID(prepared["order_id"]))
    assert order is not None and order.status == "refund_requested"
    assert [
        e.event_type
        for e in events_for(db, prepared["order_id"])
        if e.event_type == "refund_approved"
    ] == []

    second = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/approve",
        headers=superuser_token_headers,
    )
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "approved"
    assert provider.calls == 2

    db.expire_all()
    order = db.get(Order, uuid.UUID(prepared["order_id"]))
    assert order is not None and order.status == "refunded"
    assert (
        len(
            [
                e
                for e in events_for(db, prepared["order_id"])
                if e.event_type == "refund_approved"
            ]
        )
        == 1
    )


def test_a_provider_exception_stores_only_a_bounded_code(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    clear_provider: None,
) -> None:
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)
    use_provider(ExplodingProvider([]))

    response = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/approve",
        headers=superuser_token_headers,
    )

    assert response.status_code == 502, response.text
    db.expire_all()
    request = db.get(RefundRequest, uuid.UUID(prepared["request"]["id"]))
    assert request is not None
    assert request.status == "approving"
    assert request.last_error == "provider_error"
    assert "provider text" not in (request.last_error or "")


def test_already_refunded_counts_as_success_and_repeat_is_idempotent(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    clear_provider: None,
) -> None:
    provider = ScriptedRefundProvider([RefundStatus.ALREADY_REFUNDED])
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)
    use_provider(provider)

    first = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/approve",
        headers=superuser_token_headers,
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/approve",
        headers=superuser_token_headers,
    )
    assert second.status_code == 200, second.text
    # The provider is never called for an already approved request.
    assert provider.calls == 1
    assert (
        len(
            [
                e
                for e in events_for(db, prepared["order_id"])
                if e.event_type == "refund_approved"
            ]
        )
        == 1
    )


@pytest.mark.parametrize("status", ["paid", "shipped", "delivered"])
def test_rejection_restores_the_stored_previous_status(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
    status: str,
) -> None:
    prepared = prepare_request(
        client, db, superuser_token_headers, shop["product"].id, status=status
    )

    response = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "Outside the refund window."},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert response.json()["decided_reason"] == "Outside the refund window."
    db.expire_all()
    order = db.get(Order, uuid.UUID(prepared["order_id"]))
    assert order is not None and order.status == status
    events = [
        e.event_type
        for e in events_for(db, prepared["order_id"])
        if e.event_type.startswith("refund_")
    ]
    assert events == ["refund_requested", "refund_rejected"]


def test_a_rejection_reason_is_required_and_bounded(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)

    missing = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/reject",
        headers=superuser_token_headers,
        json={},
    )
    assert missing.status_code == 422

    too_long = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "x" * 501},
    )
    assert too_long.status_code == 422


def test_a_decided_request_cannot_be_rejected_twice(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)
    first = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "No."},
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"{ADMIN_REFUNDS}/{prepared['request']['id']}/reject",
        headers=superuser_token_headers,
        json={"reason": "Still no."},
    )
    assert second.status_code == 409, second.text


def test_the_list_filters_by_status_and_requires_a_superuser(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)

    listed = client.get(ADMIN_REFUNDS, headers=superuser_token_headers)
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()] == [prepared["request"]["id"]]

    filtered = client.get(
        f"{ADMIN_REFUNDS}?status=approved", headers=superuser_token_headers
    )
    assert filtered.status_code == 200
    assert filtered.json() == []

    invalid = client.get(
        f"{ADMIN_REFUNDS}?status=teleported", headers=superuser_token_headers
    )
    assert invalid.status_code == 422

    assert client.get(ADMIN_REFUNDS).status_code == 401
    assert (
        client.get(ADMIN_REFUNDS, headers=normal_user_token_headers).status_code == 403
    )


def test_a_non_superuser_cannot_decide(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    shop: dict[str, Any],
) -> None:
    prepared = prepare_request(client, db, superuser_token_headers, shop["product"].id)
    request_id = prepared["request"]["id"]

    approve = client.post(
        f"{ADMIN_REFUNDS}/{request_id}/approve",
        headers=normal_user_token_headers,
    )
    reject = client.post(
        f"{ADMIN_REFUNDS}/{request_id}/reject",
        headers=normal_user_token_headers,
        json={"reason": "Nope."},
    )

    assert approve.status_code == 403
    assert reject.status_code == 403
    db.expire_all()
    order = db.get(Order, uuid.UUID(prepared["order_id"]))
    assert order is not None and order.status == "refund_requested"
