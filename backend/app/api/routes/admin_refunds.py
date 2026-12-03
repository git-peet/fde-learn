"""Superuser-only refund request decisions.

Approval is a retryable saga: one short transaction records the admin and moves
the request to ``approving``, the provider is called with the request id as its
idempotency key and with no transaction open, and a second transaction settles
the outcome. A provider failure leaves the request retryable.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import select

from app.api.deps import CurrentUser, SessionDep, get_current_active_superuser
from app.orders.state import CheckoutConflict
from app.payments.base import PaymentProviderError
from app.payments.deps import PaymentProviderDep
from app.payments.models import Payment
from app.refunds import service
from app.refunds.models import REFUND_STATUSES, RefundRequest
from app.refunds.schemas import RefundDecision, RefundRequestPublic

router = APIRouter(
    prefix="/admin/refund-requests",
    tags=["admin-refunds"],
    dependencies=[Depends(get_current_active_superuser)],
)

SkipParam = Annotated[int, Query(ge=0, description="Rows to skip")]
LimitParam = Annotated[int, Query(ge=1, le=100, description="Rows to return")]


def _public(request: RefundRequest) -> RefundRequestPublic:
    return RefundRequestPublic.model_validate(request)


@router.get("", response_model=list[RefundRequestPublic])
def list_refund_requests(
    *,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=20)] = None,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """Every refund request, newest first, optionally filtered by status."""
    if status is not None and status not in REFUND_STATUSES:
        raise HTTPException(status_code=422, detail="Unknown refund status")
    return [
        _public(request)
        for request in service.list_refund_requests(
            session, status=status, skip=skip, limit=limit
        )
    ]


@router.post("/{request_id}/approve", response_model=RefundRequestPublic)
def approve(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    provider: PaymentProviderDep,
    request_id: uuid.UUID,
) -> Any:
    """Refund the payment, retryably, keyed on the request id."""
    try:
        request = service.begin_approval(session, request_id, admin_id=current_user.id)
    except service.RefundRequestNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    if request is None:
        # Already approved: the provider must not be called again.
        existing = session.get(RefundRequest, request_id)
        assert existing is not None
        return _public(existing)

    payment = session.exec(
        select(Payment).where(Payment.order_id == request.order_id)
    ).one_or_none()
    if payment is None:  # pragma: no cover - creation requires a payment
        service.record_provider_error(session, request_id)
        raise HTTPException(status_code=409, detail="Nothing to refund")

    try:
        result = provider.refund_payment(
            payment_reference=payment.provider_reference,
            refund_request_id=request.id,
        )
    except PaymentProviderError:
        service.record_provider_error(session, request_id)
        raise HTTPException(
            status_code=502,
            detail="The provider refused the refund; retry is allowed",
        ) from None

    try:
        settled = service.finish_approval(
            session, request_id, result=result, admin_id=current_user.id
        )
    except service.RefundProviderFailure as exc:
        raise HTTPException(
            status_code=502,
            detail="The refund was not accepted; retry is allowed",
        ) from exc
    return _public(settled)


@router.post("/{request_id}/reject", response_model=RefundRequestPublic)
def reject(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    request_id: uuid.UUID,
    decision: RefundDecision,
) -> Any:
    """Reject the request and restore the order's stored previous status."""
    try:
        request = service.reject_refund_request(
            session,
            request_id,
            admin_id=current_user.id,
            reason=decision.reason,
        )
    except service.RefundRequestNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return _public(request)
