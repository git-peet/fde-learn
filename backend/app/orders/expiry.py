"""Expire pending orders and release their reservations.

A checkout reserves stock and a coupon use before payment is confirmed. If the
customer never pays, that reservation has to be released: this module cancels
pending orders older than ``PENDING_ORDER_TTL`` and puts the stock and the
coupon use back, using the same ``apply_cancellation`` helper as the payment
webhook.

Safety:

- candidates are selected without locks, then each one is re-read with
  ``SELECT ... FOR UPDATE`` and re-checked. An order that the webhook already
  moved to ``paid`` is skipped, so the two paths cannot both win.
- each order is handled in its own transaction, so a rerun is harmless and
  locks are held for the shortest time.
- the customer's cart is left untouched (still ``open`` with its items and its
  coupon attached, whose use has been released) so they can retry.

Run it as ``python -m app.orders.expiry``; the Compose ``expiry-worker`` does
that every minute.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app.audit.service import record_audit
from app.core.db import engine
from app.models import get_datetime_utc
from app.orders.checkout import apply_cancellation
from app.orders.models import Order
from app.orders.state import ORDER_STATUS_PENDING
from app.outbox.events import CANCELLATION_REASON_EXPIRY

logger = logging.getLogger(__name__)

PENDING_ORDER_TTL = timedelta(minutes=15)
AUDIT_ACTION_ORDER_EXPIRED = "order_expired"


@dataclass(frozen=True)
class ExpiryReport:
    """What one run did. ``skipped`` marks orders owned by another transition."""

    examined: int
    expired: int
    skipped: int


def expire_pending_orders(
    session: Session,
    *,
    now: datetime | None = None,
    ttl: timedelta = PENDING_ORDER_TTL,
) -> ExpiryReport:
    """Cancel pending orders older than ``ttl`` and release their reservations."""
    timestamp = now or get_datetime_utc()
    cutoff = timestamp - ttl

    candidate_ids = list(
        session.exec(
            select(Order.id)
            .where(
                col(Order.status) == ORDER_STATUS_PENDING,
                col(Order.created_at) < cutoff,
            )
            .order_by(col(Order.created_at), col(Order.id))
        ).all()
    )

    expired = 0
    skipped = 0
    for order_id in candidate_ids:
        order = session.exec(
            select(Order).where(col(Order.id) == order_id).with_for_update()
        ).one_or_none()

        if (
            order is None
            or order.status != ORDER_STATUS_PENDING
            or order.created_at >= cutoff
        ):
            session.rollback()
            skipped += 1
            continue

        apply_cancellation(
            session,
            order,
            reason=CANCELLATION_REASON_EXPIRY,
            now=timestamp,
        )
        record_audit(
            session,
            action=AUDIT_ACTION_ORDER_EXPIRED,
            entity="order",
            entity_id=order.id,
            data={
                "reason": "pending_order_expired",
                "ttl_minutes": int(ttl.total_seconds() // 60),
                "total_cents": order.total_cents,
            },
        )
        session.commit()
        expired += 1

    return ExpiryReport(examined=len(candidate_ids), expired=expired, skipped=skipped)


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    with Session(engine) as session:
        report = expire_pending_orders(session)

    logger.info(
        "expire_pending_orders: examined=%d expired=%d skipped=%d",
        report.examined,
        report.expired,
        report.skipped,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
