"""Superuser-only fulfilment of orders.

The router declares the superuser dependency once, so a route added later cannot
be left unprotected. Every transition is decided by the state machine: only the
documented predecessor succeeds, everything else is a 409 conflict.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, col, select

from app.api.deps import CurrentUser, SessionDep, get_current_active_superuser
from app.models import User
from app.orders.checkout import order_payload
from app.orders.fulfilment import admin_cancel_order, deliver_order, ship_order
from app.orders.models import Order
from app.orders.schemas import OrderAdminPublic
from app.orders.state import ORDER_STATUSES, CheckoutConflict

router = APIRouter(
    prefix="/admin/orders",
    tags=["admin-orders"],
    dependencies=[Depends(get_current_active_superuser)],
)

SkipParam = Annotated[int, Query(ge=0, description="Rows to skip")]
LimitParam = Annotated[int, Query(ge=1, le=100, description="Rows to return")]


def _locked_order(session: Session, order_id: uuid.UUID) -> Order:
    """Lock the order so two admins cannot act on it at the same time."""
    order = session.exec(
        select(Order).where(col(Order.id) == order_id).with_for_update()
    ).one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


def _admin_payload(session: Session, order: Order) -> OrderAdminPublic:
    base = order_payload(session, order)
    user = session.get(User, order.user_id)
    return OrderAdminPublic(
        **base.model_dump(),
        user_id=order.user_id,
        user_email=user.email if user is not None else "",
    )


def _commit_and_payload(session: Session, order: Order) -> OrderAdminPublic:
    session.commit()
    session.refresh(order)
    return _admin_payload(session, order)


def _conflict(exc: CheckoutConflict) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("", response_model=list[OrderAdminPublic])
def list_orders(
    *,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=20)] = None,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """Every order, newest first, optionally filtered by status."""
    if status is not None and status not in ORDER_STATUSES:
        raise HTTPException(status_code=422, detail="Unknown order status")

    statement = select(Order)
    if status is not None:
        statement = statement.where(col(Order.status) == status)
    rows = session.exec(
        statement.order_by(col(Order.created_at).desc(), col(Order.id).desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return [_admin_payload(session, order) for order in rows]


@router.post("/{order_id}/ship", response_model=OrderAdminPublic)
def ship(*, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID) -> Any:
    """Move a paid order to shipped."""
    order = _locked_order(session, order_id)
    try:
        ship_order(session, order, actor_user_id=current_user.id)
    except CheckoutConflict as exc:
        raise _conflict(exc) from exc
    return _commit_and_payload(session, order)


@router.post("/{order_id}/deliver", response_model=OrderAdminPublic)
def deliver(
    *, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID
) -> Any:
    """Move a shipped order to delivered."""
    order = _locked_order(session, order_id)
    try:
        deliver_order(session, order, actor_user_id=current_user.id)
    except CheckoutConflict as exc:
        raise _conflict(exc) from exc
    return _commit_and_payload(session, order)


@router.post("/{order_id}/cancel", response_model=OrderAdminPublic)
def cancel(
    *, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID
) -> Any:
    """Cancel a paid order, restocking and releasing its coupon.

    Refunds are P4.5: until then the audit row records the payment status so an
    unreconciled payment is visible.
    """
    order = _locked_order(session, order_id)
    try:
        admin_cancel_order(session, order, actor_user_id=current_user.id)
    except CheckoutConflict as exc:
        raise _conflict(exc) from exc
    return _commit_and_payload(session, order)
