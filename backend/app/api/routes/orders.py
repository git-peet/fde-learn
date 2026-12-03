"""Customer order reads and self-service cancellation.

Every route is owner-scoped: another user's order answers 404, never 403, so the
API does not leak that an order exists.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlmodel import Session, col, select

from app.api.deps import CurrentUser, SessionDep
from app.orders.checkout import cancel_order, order_payload
from app.orders.history import list_orders, order_timeline
from app.orders.models import Order
from app.orders.schemas import OrderDetailPublic, OrderPublic
from app.orders.state import ORDER_STATUS_PENDING, CheckoutConflict
from app.outbox.events import CANCELLATION_REASON_CUSTOMER
from app.payments.models import Payment
from app.refunds import service as refund_service
from app.refunds.models import RefundRequest
from app.refunds.schemas import RefundRequestCreate, RefundRequestPublic

router = APIRouter(prefix="/orders", tags=["orders"])

SkipParam = Annotated[int, Query(ge=0, description="Rows to skip")]
LimitParam = Annotated[int, Query(ge=1, le=100, description="Rows to return")]


def _own_order(session: Session, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    """Return the caller's order or 404 (never 403, to avoid leaking existence)."""
    order = session.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def _detail(session: Session, order: Order) -> OrderDetailPublic:
    payload = order_payload(session, order)
    return OrderDetailPublic(
        **payload.model_dump(), timeline=order_timeline(session, order.id)
    )


@router.get("", response_model=list[OrderPublic])
def read_orders(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """Return the caller's orders, newest first."""
    return [
        order_payload(session, order)
        for order in list_orders(
            session, user_id=current_user.id, skip=skip, limit=limit
        )
    ]


@router.get("/{order_id}", response_model=OrderDetailPublic)
def read_order(
    *, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID
) -> Any:
    """Return one of the caller's orders with its timeline."""
    return _detail(session, _own_order(session, current_user.id, order_id))


@router.post("/{order_id}/refund-requests", response_model=RefundRequestPublic)
def request_refund(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    order_id: uuid.UUID,
    payload: RefundRequestCreate,
) -> Any:
    """Ask for a full refund of one of the caller's paid, shipped or delivered orders."""
    order = _own_order(session, current_user.id, order_id)
    payment = session.exec(
        select(Payment).where(col(Payment.order_id) == order.id)
    ).one_or_none()
    if payment is None:
        raise HTTPException(status_code=409, detail="There is no payment to refund")
    try:
        request = refund_service.create_refund_request(
            session,
            order=order,
            payment=payment,
            user_id=current_user.id,
            reason=payload.reason,
        )
    except CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return RefundRequestPublic.model_validate(request)


@router.get("/{order_id}/refund-requests", response_model=list[RefundRequestPublic])
def read_refund_requests(
    *, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID
) -> Any:
    """The caller's refund requests for one of their orders, newest first."""
    order = _own_order(session, current_user.id, order_id)
    rows = session.exec(
        select(RefundRequest)
        .where(col(RefundRequest.order_id) == order.id)
        .order_by(col(RefundRequest.created_at).desc(), col(RefundRequest.id).desc())
    ).all()
    return [RefundRequestPublic.model_validate(row) for row in rows]


@router.post(
    "/{order_id}/refund-requests/{request_id}/withdraw",
    response_model=RefundRequestPublic,
)
def withdraw_refund_request(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    order_id: uuid.UUID,
    request_id: uuid.UUID,
) -> Any:
    """Withdraw one of the caller's refund requests while it is under review."""
    order = _own_order(session, current_user.id, order_id)
    try:
        request = refund_service.withdraw_refund_request(
            session,
            request_id,
            order=order,
            user_id=current_user.id,
        )
    except refund_service.RefundRequestNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return RefundRequestPublic.model_validate(request)


@router.post("/{order_id}/cancel", response_model=OrderDetailPublic)
def cancel_my_order(
    *, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID
) -> Any:
    """Cancel one of the caller's pending orders.

    The state machine decides whether the change is legal: a paid or shipped
    order answers 409 (cancelling a paid order is a refund decision), and a
    repeated cancel answers 409 too. Stock and coupon use come back through the
    same helper checkout and the expiry worker use.
    """
    # Lock the row so two parallel cancels serialize here rather than both
    # restocking; the owner check stays a 404 and never a 403.
    order = session.exec(
        select(Order).where(col(Order.id) == order_id).with_for_update()
    ).one_or_none()
    if order is None or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != ORDER_STATUS_PENDING:
        # Cancelling a paid order is money movement (admin + refund, P4.5), so
        # the customer route only ever cancels a pending order.
        raise HTTPException(
            status_code=409,
            detail=f"Cannot move an order from {order.status} to cancelled.",
        )

    try:
        cancel_order(session, order, reason=CANCELLATION_REASON_CUSTOMER)
    except CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return _detail(session, order)
