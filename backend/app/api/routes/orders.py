"""Customer order reads.

Only the single-order read exists in this phase: checkout returns its order, and
the confirmation page needs to reload it by id. The order list belongs to P4.3.
"""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlmodel import Session

from app.api.deps import CurrentUser, SessionDep
from app.orders.checkout import order_payload
from app.orders.models import Order
from app.orders.schemas import OrderPublic

router = APIRouter(prefix="/orders", tags=["orders"])


def _own_order(session: Session, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    """Return the caller's order or 404 (never 403, to avoid leaking existence)."""
    order = session.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.get("/{order_id}", response_model=OrderPublic)
def read_order(
    *, session: SessionDep, current_user: CurrentUser, order_id: uuid.UUID
) -> Any:
    """Return one of the caller's orders."""
    return order_payload(session, _own_order(session, current_user.id, order_id))
