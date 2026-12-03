"""Checkout service: reserve in transaction 1, pay outside, settle in 2.

The caller (the checkout route) must not hold a transaction open around the
provider call. This module therefore commits each phase itself:

- ``begin_order`` is transaction 1: lock product rows, verify, total, reserve
  the coupon, write the pending order with its snapshots, decrement stock and
  write ledger rows.
- ``record_payment`` and ``cancel_order`` are transaction 2, chosen after the
  provider answered.
"""

import uuid
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.audit.service import record_audit
from app.catalog.models import Product, StockMovement
from app.models import get_datetime_utc
from app.orders.models import (
    STOCK_REASON_ORDER_CANCELLED,
    STOCK_REASON_ORDER_RESERVED,
    Order,
    OrderItem,
)
from app.orders.schemas import (
    OrderItemPublic,
    OrderPublic,
    PaymentPublic,
    ShippingAddressPublic,
)
from app.orders.state import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_PENDING,
    CheckoutConflict,
    require_transition,
)
from app.outbox.events import (
    CANCELLATION_REASON_PAYMENT_FAILURE,
    CANCELLATION_REASONS,
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_CREATED,
)
from app.outbox.service import record_outbox_event
from app.payments.base import PaymentIntent, PaymentProvider
from app.payments.models import Payment
from app.shop.coupons import coupon_problem, release_coupon_use, reserve_coupon_use
from app.shop.models import (
    CART_STATUS_OPEN,
    Address,
    Cart,
    CartItem,
    Coupon,
)
from app.shop.pricing import line_total_cents, order_totals

# Re-exported: the checkout route catches this class to answer HTTP 409.
__all__ = ["CheckoutConflict"]


class OrderNotFound(Exception):
    """The referenced address (or order) is missing or belongs to someone else."""


def find_order_by_key(
    session: Session, user_id: uuid.UUID, idempotency_key: str
) -> Order | None:
    return session.exec(
        select(Order).where(
            col(Order.user_id) == user_id,
            col(Order.idempotency_key) == idempotency_key,
        )
    ).first()


def payment_for_order(session: Session, order_id: uuid.UUID) -> Payment | None:
    return session.exec(
        select(Payment).where(col(Payment.order_id) == order_id)
    ).first()


def order_items(session: Session, order_id: uuid.UUID) -> list[OrderItem]:
    return list(
        session.exec(
            select(OrderItem)
            .where(col(OrderItem.order_id) == order_id)
            .order_by(col(OrderItem.created_at), col(OrderItem.id))
        ).all()
    )


def begin_order(
    session: Session,
    *,
    user_id: uuid.UUID,
    address_id: uuid.UUID,
    idempotency_key: str,
    now: datetime | None = None,
) -> Order:
    """Transaction 1: reserve stock and coupon, write the pending order."""
    timestamp = now or get_datetime_utc()

    address = session.get(Address, address_id)
    if address is None or address.user_id != user_id:
        raise OrderNotFound("Address not found")

    cart = session.exec(
        select(Cart).where(
            col(Cart.user_id) == user_id, col(Cart.status) == CART_STATUS_OPEN
        )
    ).first()
    if cart is None:
        raise CheckoutConflict("Your cart is empty")
    items = list(
        session.exec(
            select(CartItem)
            .where(col(CartItem.cart_id) == cart.id)
            .order_by(col(CartItem.product_id))
        ).all()
    )
    if not items:
        raise CheckoutConflict("Your cart is empty")

    product_ids = sorted({item.product_id for item in items})
    products = {
        product.id: product
        for product in session.exec(
            select(Product)
            .where(col(Product.id).in_(product_ids))
            .order_by(col(Product.id))
            .with_for_update()
        ).all()
    }

    for item in items:
        product = products.get(item.product_id)
        if product is None or not product.is_active:
            raise CheckoutConflict("A product in your cart is no longer available")
        if product.stock_qty < item.quantity:
            raise CheckoutConflict(f"Not enough stock for {product.name}")

    coupon = session.get(Coupon, cart.coupon_id) if cart.coupon_id else None
    if coupon is not None:
        problem = coupon_problem(coupon, timestamp)
        if problem is not None:
            raise CheckoutConflict("The coupon in your cart is no longer valid")

    lines = [(products[item.product_id].price_cents, item.quantity) for item in items]
    totals = order_totals(lines, coupon)

    if coupon is not None and not reserve_coupon_use(session, coupon.id):
        raise CheckoutConflict("The coupon in your cart has been used up")

    order = Order(
        user_id=user_id,
        status=ORDER_STATUS_PENDING,
        subtotal_cents=totals.subtotal_cents,
        discount_cents=totals.discount_cents,
        shipping_cents=totals.shipping_cents,
        total_cents=totals.total_cents,
        coupon_id=coupon.id if coupon else None,
        shipping_full_name=address.full_name,
        shipping_line1=address.line1,
        shipping_line2=address.line2,
        shipping_city=address.city,
        shipping_postal_code=address.postal_code,
        shipping_country=address.country,
        idempotency_key=idempotency_key,
    )
    session.add(order)
    session.flush()

    for item in items:
        product = products[item.product_id]
        session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                name=product.name,
                unit_price_cents=product.price_cents,
                quantity=item.quantity,
            )
        )
        product.stock_qty -= item.quantity
        product.updated_at = timestamp
        session.add(product)
        session.add(
            StockMovement(
                product_id=product.id,
                delta=-item.quantity,
                reason=STOCK_REASON_ORDER_RESERVED,
                order_id=order.id,
            )
        )

    order_summary = {
        "subtotal_cents": order.subtotal_cents,
        "discount_cents": order.discount_cents,
        "shipping_cents": order.shipping_cents,
        "total_cents": order.total_cents,
        "item_count": len(items),
    }
    record_audit(
        session,
        action=OUTBOX_ORDER_CREATED,
        entity="order",
        entity_id=order.id,
        actor_user_id=order.user_id,
        data=order_summary,
    )
    record_outbox_event(
        session,
        event_type=OUTBOX_ORDER_CREATED,
        entity="order",
        entity_id=order.id,
        payload={
            "order_id": str(order.id),
            "status": ORDER_STATUS_PENDING,
            **order_summary,
        },
    )

    try:
        session.commit()
    except IntegrityError:
        # A concurrent request used the same idempotency key.
        session.rollback()
        raise
    session.refresh(order)
    return order


def record_payment(session: Session, order: Order, intent: PaymentIntent) -> Payment:
    """Transaction 2 (success): persist the provider's payment attempt."""
    payment = Payment(
        order_id=order.id,
        provider="mock",
        provider_reference=intent.reference,
        status="pending",
        amount_cents=intent.amount_cents,
        currency=intent.currency,
    )
    session.add(payment)
    session.commit()
    session.refresh(payment)
    return payment


def apply_cancellation(
    session: Session,
    order: Order,
    *,
    reason: str,
    now: datetime | None = None,
) -> Order:
    """Restock, release the coupon and mark the order cancelled.

    Mutates only: the caller owns the transaction. Checkout (P3.2) wraps it in
    ``cancel_order``; the payment webhook (P3.3) calls it inside its own
    transaction so the cancellation lands together with the event marker.

    The state machine is consulted first, so a cancellation the table forbids
    raises ``InvalidTransition`` (an HTTP 409 conflict) before anything is
    written.
    """
    require_transition(order.status, ORDER_STATUS_CANCELLED)
    if reason not in CANCELLATION_REASONS:
        # A programming error, not a client conflict.
        raise ValueError(f"unknown cancellation reason: {reason}")
    previous_status = order.status
    timestamp = now or get_datetime_utc()
    coupon_released = order.coupon_id is not None
    for item in order_items(session, order.id):
        product = session.get(Product, item.product_id)
        if product is None:
            continue
        product.stock_qty += item.quantity
        product.updated_at = timestamp
        session.add(product)
        session.add(
            StockMovement(
                product_id=product.id,
                delta=item.quantity,
                reason=STOCK_REASON_ORDER_CANCELLED,
                order_id=order.id,
            )
        )

    if order.coupon_id is not None:
        release_coupon_use(session, order.coupon_id)

    order.status = ORDER_STATUS_CANCELLED
    order.updated_at = timestamp
    session.add(order)

    record_outbox_event(
        session,
        event_type=OUTBOX_ORDER_CANCELLED,
        entity="order",
        entity_id=order.id,
        payload={
            "order_id": str(order.id),
            "reason": reason,
            "previous_status": previous_status,
            "coupon_released": coupon_released,
        },
    )
    return order


def cancel_order(
    session: Session,
    order: Order,
    *,
    reason: str = CANCELLATION_REASON_PAYMENT_FAILURE,
    now: datetime | None = None,
) -> Order:
    """Transaction 2 (failure): cancel, restock, release and commit."""
    previous_status = order.status
    apply_cancellation(session, order, reason=reason, now=now)
    record_audit(
        session,
        action=OUTBOX_ORDER_CANCELLED,
        entity="order",
        entity_id=order.id,
        actor_user_id=order.user_id,
        data={"reason": reason, "previous_status": previous_status},
    )
    session.commit()
    session.refresh(order)
    return order


def order_payload(session: Session, order: Order) -> OrderPublic:
    coupon_code = None
    if order.coupon_id is not None:
        coupon = session.get(Coupon, order.coupon_id)
        coupon_code = coupon.code if coupon else None

    items = [
        OrderItemPublic(
            id=item.id,
            product_id=item.product_id,
            name=item.name,
            unit_price_cents=item.unit_price_cents,
            quantity=item.quantity,
            line_total_cents=line_total_cents(item.unit_price_cents, item.quantity),
        )
        for item in order_items(session, order.id)
    ]

    return OrderPublic(
        id=order.id,
        status=order.status,
        subtotal_cents=order.subtotal_cents,
        discount_cents=order.discount_cents,
        shipping_cents=order.shipping_cents,
        total_cents=order.total_cents,
        coupon_code=coupon_code,
        shipping_address=ShippingAddressPublic(
            full_name=order.shipping_full_name,
            line1=order.shipping_line1,
            line2=order.shipping_line2,
            city=order.shipping_city,
            postal_code=order.shipping_postal_code,
            country=order.shipping_country,
        ),
        items=items,
        created_at=order.created_at,
    )


def payment_payload(payment: Payment) -> PaymentPublic:
    return PaymentPublic(
        reference=payment.provider_reference,
        status=payment.status,
        amount_cents=payment.amount_cents,
        currency=payment.currency,
    )


def deliver_confirmation_if_supported(
    provider: PaymentProvider, intent: PaymentIntent
) -> bool:
    """Ask the provider to deliver its own webhook, if it can.

    Delivery is an optional capability: a real provider needs nothing here, the
    mock posts its own signed callback so a purchase completes without a manual
    step. This must only be called after the payment row is committed, and it
    never raises: a failed delivery leaves the order pending for the expiry
    worker.
    """
    deliver = getattr(provider, "deliver_confirmation", None)
    if not callable(deliver):
        return False
    return bool(deliver(intent))
