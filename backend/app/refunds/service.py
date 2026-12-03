"""Refund request lifecycle: create, approve (retryable saga), reject.

Every helper that mutates commits its own short transaction; the provider call
between the two approval transactions happens with no transaction open, exactly
like the payment webhook's settlement path.
"""

import uuid
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.audit.service import record_audit
from app.models import get_datetime_utc
from app.orders.models import Order
from app.orders.state import (
    ORDER_STATUS_REFUND_REQUESTED,
    ORDER_STATUS_REFUNDED,
    CheckoutConflict,
    require_transition,
)
from app.outbox.events import (
    OUTBOX_REFUND_APPROVED,
    OUTBOX_REFUND_REJECTED,
    OUTBOX_REFUND_REQUESTED,
    OUTBOX_REFUND_WITHDRAWN,
)
from app.outbox.service import record_outbox_event
from app.payments.base import RefundResult, RefundStatus
from app.payments.models import Payment
from app.refunds.models import (
    ACTIVE_REFUND_STATUSES,
    MAX_REFUND_REQUESTS_PER_ORDER,
    REFUND_ERROR_FAILED,
    REFUND_ERROR_PROVIDER,
    REFUND_ERROR_UNKNOWN_PAYMENT,
    REFUND_STATUS_APPROVED,
    REFUND_STATUS_APPROVING,
    REFUND_STATUS_REJECTED,
    REFUND_STATUS_REQUESTED,
    REFUND_STATUS_WITHDRAWN,
    RefundRequest,
)

PROVIDER_REFERENCE_MAX = 200


class RefundRequestNotFound(Exception):
    """The refund request does not exist."""


class RefundProviderFailure(Exception):
    """The provider refused the refund; the request stays approving."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _lock(session: Session, request_id: uuid.UUID) -> RefundRequest:
    request = session.exec(
        select(RefundRequest)
        .where(col(RefundRequest.id) == request_id)
        .with_for_update()
    ).one_or_none()
    if request is None:
        raise RefundRequestNotFound("Refund request not found")
    return request


def active_request(session: Session, order_id: uuid.UUID) -> RefundRequest | None:
    return session.exec(
        select(RefundRequest).where(
            col(RefundRequest.order_id) == order_id,
            col(RefundRequest.status).in_(ACTIVE_REFUND_STATUSES),
        )
    ).first()


def list_refund_requests(
    session: Session, *, status: str | None, skip: int, limit: int
) -> list[RefundRequest]:
    statement = select(RefundRequest)
    if status is not None:
        statement = statement.where(col(RefundRequest.status) == status)
    return list(
        session.exec(
            statement.order_by(
                col(RefundRequest.created_at).desc(),
                col(RefundRequest.id).desc(),
            )
            .offset(skip)
            .limit(limit)
        ).all()
    )


def create_refund_request(
    session: Session,
    *,
    order: Order,
    payment: Payment,
    user_id: uuid.UUID,
    reason: str | None,
    now: datetime | None = None,
) -> RefundRequest:
    """Request a full refund of a paid, shipped or delivered order."""
    attempts = session.exec(
        select(func.count())
        .select_from(RefundRequest)
        .where(col(RefundRequest.order_id) == order.id)
    ).one()
    if attempts >= MAX_REFUND_REQUESTS_PER_ORDER:
        raise CheckoutConflict(
            "This order has reached the limit of two refund requests. "
            "Contact support to continue."
        )

    if active_request(session, order.id) is not None:
        raise CheckoutConflict("A refund request is already open for this order")

    require_transition(order.status, ORDER_STATUS_REFUND_REQUESTED)
    previous_status = order.status
    timestamp = now or get_datetime_utc()

    request = RefundRequest(
        order_id=order.id,
        status=REFUND_STATUS_REQUESTED,
        previous_order_status=previous_status,
        amount_cents=payment.amount_cents,
        reason=reason,
    )
    session.add(request)
    order.status = ORDER_STATUS_REFUND_REQUESTED
    order.updated_at = timestamp
    session.add(order)
    session.flush()

    record_audit(
        session,
        action=OUTBOX_REFUND_REQUESTED,
        entity="order",
        entity_id=order.id,
        actor_user_id=user_id,
        data={
            "refund_request_id": str(request.id),
            "amount_cents": request.amount_cents,
            "previous_status": previous_status,
        },
    )
    record_outbox_event(
        session,
        event_type=OUTBOX_REFUND_REQUESTED,
        entity="order",
        entity_id=order.id,
        payload={
            "refund_request_id": str(request.id),
            "order_id": str(order.id),
            "amount_cents": request.amount_cents,
            "previous_status": previous_status,
        },
    )

    try:
        session.commit()
    except IntegrityError:
        # The partial unique index rejected a concurrent second request.
        session.rollback()
        raise CheckoutConflict(
            "A refund request is already open for this order"
        ) from None
    session.refresh(request)
    return request


def begin_approval(
    session: Session,
    request_id: uuid.UUID,
    *,
    admin_id: uuid.UUID,
    now: datetime | None = None,
) -> RefundRequest | None:
    """Transaction 1: record the admin and move the request to ``approving``.

    Returns ``None`` when the request is already approved, so the route can
    answer 200 without calling the provider again.
    """
    request = _lock(session, request_id)
    if request.status == REFUND_STATUS_APPROVED:
        session.commit()
        return None
    if request.status == REFUND_STATUS_REJECTED:
        session.commit()
        raise CheckoutConflict("This refund request was rejected")

    timestamp = now or get_datetime_utc()
    first_attempt = request.status == REFUND_STATUS_REQUESTED
    request.status = REFUND_STATUS_APPROVING
    request.decided_by_user_id = admin_id
    request.updated_at = timestamp
    session.add(request)

    if first_attempt:
        record_audit(
            session,
            action="refund_approval_started",
            entity="refund_request",
            entity_id=request.id,
            actor_user_id=admin_id,
            data={"order_id": str(request.order_id)},
        )
    session.commit()
    session.refresh(request)
    return request


def finish_approval(
    session: Session,
    request_id: uuid.UUID,
    *,
    result: RefundResult,
    admin_id: uuid.UUID,
    now: datetime | None = None,
) -> RefundRequest:
    """Transaction 2: settle a provider success, or record a failure code."""
    request = _lock(session, request_id)
    if request.status == REFUND_STATUS_APPROVED:
        session.commit()
        return request

    if result.status not in (RefundStatus.SUCCEEDED, RefundStatus.ALREADY_REFUNDED):
        request.last_error = _error_code(result.status)
        request.updated_at = now or get_datetime_utc()
        session.add(request)
        session.commit()
        raise RefundProviderFailure(request.last_error)

    timestamp = now or get_datetime_utc()
    order = session.get(Order, request.order_id)
    if order is None:  # pragma: no cover - FK RESTRICT keeps this impossible
        session.rollback()
        raise RefundRequestNotFound("Order not found")
    payment = session.exec(
        select(Payment).where(col(Payment.order_id) == request.order_id)
    ).one_or_none()

    require_transition(order.status, ORDER_STATUS_REFUNDED)
    request.status = REFUND_STATUS_APPROVED
    request.last_error = None
    request.updated_at = timestamp
    session.add(request)

    if payment is not None:
        payment.status = "refunded"
        payment.updated_at = timestamp
        session.add(payment)

    order.status = ORDER_STATUS_REFUNDED
    order.updated_at = timestamp
    session.add(order)

    record_audit(
        session,
        action=OUTBOX_REFUND_APPROVED,
        entity="order",
        entity_id=order.id,
        actor_user_id=admin_id,
        data={
            "refund_request_id": str(request.id),
            "amount_cents": request.amount_cents,
            "provider_status": result.status.value,
            "refund_reference": (result.refund_reference or "")[
                :PROVIDER_REFERENCE_MAX
            ],
        },
    )
    record_outbox_event(
        session,
        event_type=OUTBOX_REFUND_APPROVED,
        entity="order",
        entity_id=order.id,
        payload={
            "refund_request_id": str(request.id),
            "order_id": str(order.id),
            "amount_cents": request.amount_cents,
            "payment_id": str(payment.id) if payment is not None else None,
        },
    )
    session.commit()
    session.refresh(request)
    return request


def record_provider_error(
    session: Session,
    request_id: uuid.UUID,
    *,
    code: str = REFUND_ERROR_PROVIDER,
    now: datetime | None = None,
) -> None:
    """Keep ``approving`` and store a bounded code; the admin can retry."""
    request = _lock(session, request_id)
    if request.status == REFUND_STATUS_APPROVED:
        session.commit()
        return
    request.last_error = code
    request.updated_at = now or get_datetime_utc()
    session.add(request)
    session.commit()


def reject_refund_request(
    session: Session,
    request_id: uuid.UUID,
    *,
    admin_id: uuid.UUID,
    reason: str,
    now: datetime | None = None,
) -> RefundRequest:
    """Reject the request and restore the order to its stored previous status."""
    request = _lock(session, request_id)
    if request.status not in (REFUND_STATUS_REQUESTED, REFUND_STATUS_APPROVING):
        session.commit()
        raise CheckoutConflict("This refund request is already decided")

    order = session.get(Order, request.order_id)
    if order is None:  # pragma: no cover - FK RESTRICT keeps this impossible
        session.rollback()
        raise RefundRequestNotFound("Order not found")

    timestamp = now or get_datetime_utc()
    require_transition(order.status, request.previous_order_status)

    request.status = REFUND_STATUS_REJECTED
    request.decided_reason = reason
    request.decided_by_user_id = admin_id
    request.updated_at = timestamp
    session.add(request)

    order.status = request.previous_order_status
    order.updated_at = timestamp
    session.add(order)

    record_audit(
        session,
        action=OUTBOX_REFUND_REJECTED,
        entity="order",
        entity_id=order.id,
        actor_user_id=admin_id,
        data={
            "refund_request_id": str(request.id),
            "reason": reason,
            "previous_status": request.previous_order_status,
        },
    )
    record_outbox_event(
        session,
        event_type=OUTBOX_REFUND_REJECTED,
        entity="order",
        entity_id=order.id,
        payload={
            "refund_request_id": str(request.id),
            "order_id": str(order.id),
            "previous_status": request.previous_order_status,
        },
    )
    session.commit()
    session.refresh(request)
    return request


def withdraw_refund_request(
    session: Session,
    request_id: uuid.UUID,
    *,
    order: Order,
    user_id: uuid.UUID,
    now: datetime | None = None,
) -> RefundRequest:
    """Withdraw a request that is still ``requested`` and restore the order.

    A request that is ``approving`` may already be talking to the provider, so
    it is refused; ``approved``, ``rejected`` and ``withdrawn`` are terminal.
    """
    request = _lock(session, request_id)
    if request.order_id != order.id:
        session.commit()
        raise RefundRequestNotFound("Refund request not found")
    if request.status != REFUND_STATUS_REQUESTED:
        session.commit()
        raise CheckoutConflict(
            "Only a refund request that is still under review can be withdrawn"
        )

    timestamp = now or get_datetime_utc()
    require_transition(order.status, request.previous_order_status)

    request.status = REFUND_STATUS_WITHDRAWN
    request.updated_at = timestamp
    session.add(request)

    order.status = request.previous_order_status
    order.updated_at = timestamp
    session.add(order)

    record_audit(
        session,
        action=OUTBOX_REFUND_WITHDRAWN,
        entity="order",
        entity_id=order.id,
        actor_user_id=user_id,
        data={
            "refund_request_id": str(request.id),
            "previous_status": request.previous_order_status,
        },
    )
    record_outbox_event(
        session,
        event_type=OUTBOX_REFUND_WITHDRAWN,
        entity="order",
        entity_id=order.id,
        payload={
            "refund_request_id": str(request.id),
            "order_id": str(order.id),
            "previous_status": request.previous_order_status,
        },
    )
    session.commit()
    session.refresh(request)
    return request


def _error_code(status: RefundStatus) -> str:
    if status is RefundStatus.UNKNOWN_PAYMENT:
        return REFUND_ERROR_UNKNOWN_PAYMENT
    if status is RefundStatus.FAILED:
        return REFUND_ERROR_FAILED
    return REFUND_ERROR_PROVIDER
