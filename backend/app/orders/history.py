"""Owner-scoped order queries and the timeline derived from outbox rows."""

import uuid

from sqlmodel import Session, col, select

from app.orders.models import Order
from app.orders.schemas import OrderTimelineEntryPublic
from app.outbox.models import OutboxEvent

ORDER_ENTITY = "order"


def list_orders(
    session: Session, *, user_id: uuid.UUID, skip: int, limit: int
) -> list[Order]:
    """The caller's orders, newest first, with ``id`` as a stable tie-break."""
    return list(
        session.exec(
            select(Order)
            .where(col(Order.user_id) == user_id)
            .order_by(col(Order.created_at).desc(), col(Order.id).desc())
            .offset(skip)
            .limit(limit)
        ).all()
    )


def order_timeline(
    session: Session, order_id: uuid.UUID
) -> list[OrderTimelineEntryPublic]:
    """What happened to the order, from the outbox rows written with each change.

    There is no separate history table and no backfill: orders created before the
    outbox existed return an empty timeline, and later phases (shipping, delivery,
    refunds) appear here as soon as they publish their events.
    """
    rows = session.exec(
        select(OutboxEvent)
        .where(
            col(OutboxEvent.entity) == ORDER_ENTITY,
            col(OutboxEvent.entity_id) == order_id,
        )
        .order_by(col(OutboxEvent.created_at), col(OutboxEvent.sequence))
    ).all()
    return [
        OrderTimelineEntryPublic(event_type=row.event_type, created_at=row.created_at)
        for row in rows
    ]
