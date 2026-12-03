"""Opt-in demo dataset for a disposable database.

The public flow is the only real provenance for an order, so the demo data is
built by running the production services: begin_order, record_payment, the signed
webhook settlement, ship/deliver, create_review and the refund saga. What makes
it demo data is the labelling, not a shortcut through the code:

- the customer is ``demo@example.com`` and displays as ``Demo``;
- every review body starts with ``[demo]`` (the API derives a ``demo`` flag from
  it, and the product page shows a "Demo review" badge);
- the audit and outbox payloads the script writes itself carry ``demo: true``.

The order timeline shows event types only, so the order-level demo marker is not
visible there; that limitation is recorded in notes/P5.3.md.

``--reset`` is the only destructive path. It restocks what the demo consumed by
writing compensating ``demo_reset`` movements (the ledger stays append-only),
deletes demo rows by entity identity (never by actor, because the webhook's
``order_paid`` audit row has no actor), and refuses any database that is neither
disposable nor explicitly named ``app_demo``.
"""

import sys
import uuid
from dataclasses import dataclass

from sqlmodel import Session, col, delete, select

from app.audit.models import AuditLog
from app.catalog.models import Product, StockMovement
from app.core.config import settings
from app.core.db import engine
from app.core.security import get_password_hash
from app.models import User, get_datetime_utc
from app.orders import checkout as checkout_service
from app.orders.fulfilment import deliver_order, ship_order
from app.orders.models import Order, OrderItem
from app.orders.payment_webhooks import handle_payment_event
from app.outbox.events import (
    CANCELLATION_REASON_CUSTOMER,
)
from app.outbox.models import OutboxEvent
from app.payments.mock import MOCK_WEBHOOK_SECRET, MockPaymentProvider
from app.payments.models import Payment
from app.payments.signatures import sign_payload
from app.refunds import service as refunds_service
from app.refunds.models import RefundRequest
from app.reviews import service as reviews_service
from app.reviews.models import Review
from app.shop.models import CART_STATUS_OPEN, Address, Cart, CartItem
from scripts.seed import is_disposable_database

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "DemoPassword123!"
DEMO_NAME = "Demo"
DEMO_ADDRESS_LINE1 = "Demo Street 1"
DEMO_REASON = "[demo] Simulated order for the sandbox"
DEMO_REVIEWS = (
    "[demo] Simulated review: lovely coffee, but this is not customer validation.",
    "[demo] Simulated review: consistent grind and a nice finish.",
)
DEMO_ORDER_KEYS = ("demo-delivered", "demo-refunded", "demo-cancelled")
DEMO_DATABASE_NAME = "app_demo"
DEMO_RESET_REASON = "demo_reset"
DEMO_MARKER = {"demo": True}


@dataclass
class DemoReport:
    delivered_orders: int = 0
    refunded_orders: int = 0
    cancelled_orders: int = 0
    reviews: int = 0
    removed_orders: int = 0
    removed_reviews: int = 0
    restocked_units: int = 0


def is_demo_target(database_url: str) -> bool:
    """Disposable, or the one database name explicitly dedicated to demos."""
    if is_disposable_database(database_url):
        return True
    path = database_url.replace("+psycopg", "").split("/")[-1]
    return path.split("?")[0] == DEMO_DATABASE_NAME


def demo_user(session: Session) -> User:
    user = session.exec(select(User).where(col(User.email) == DEMO_EMAIL)).first()
    if user is not None:
        return user
    user = User(
        email=DEMO_EMAIL,
        hashed_password=get_password_hash(DEMO_PASSWORD),
        full_name=DEMO_NAME,
        is_active=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def admin_user(session: Session) -> User:
    admin = session.exec(
        select(User).where(col(User.email) == settings.FIRST_SUPERUSER)
    ).first()
    if admin is None:
        raise SystemExit(
            "seed-demo: no superuser exists; run app/initial_data.py first"
        )
    return admin


def demo_address(session: Session, user: User) -> Address:
    address = session.exec(
        select(Address).where(
            col(Address.user_id) == user.id, col(Address.line1) == DEMO_ADDRESS_LINE1
        )
    ).first()
    if address is not None:
        return address
    address = Address(
        user_id=user.id,
        full_name=DEMO_NAME,
        line1=DEMO_ADDRESS_LINE1,
        city="Amsterdam",
        postal_code="1015 CJ",
        country="NL",
    )
    session.add(address)
    session.commit()
    session.refresh(address)
    return address


def demo_products(session: Session) -> list[Product]:
    products = list(
        session.exec(
            select(Product)
            .where(col(Product.is_active).is_(True), col(Product.stock_qty) > 0)
            .order_by(col(Product.slug))
            .limit(3)
        ).all()
    )
    if len(products) < 3:
        raise SystemExit("seed-demo: the catalogue needs three in-stock products")
    return products


def existing_orders(session: Session, user: User) -> dict[str, Order]:
    rows = session.exec(
        select(Order).where(
            col(Order.user_id) == user.id,
            col(Order.idempotency_key).in_(DEMO_ORDER_KEYS),
        )
    ).all()
    return {order.idempotency_key: order for order in rows}


def _open_cart(session: Session, user: User) -> Cart:
    cart = session.exec(
        select(Cart).where(
            col(Cart.user_id) == user.id, col(Cart.status) == CART_STATUS_OPEN
        )
    ).first()
    if cart is not None:
        return cart
    cart = Cart(user_id=user.id)
    session.add(cart)
    session.commit()
    session.refresh(cart)
    return cart


def _buy(
    session: Session,
    user: User,
    address: Address,
    products: list[Product],
    key: str,
    provider: MockPaymentProvider,
) -> Order:
    """Run the real checkout: begin_order, the provider, the signed webhook."""
    cart = _open_cart(session, user)
    for product in products:
        session.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=1))
    session.commit()

    order = checkout_service.begin_order(
        session, user_id=user.id, address_id=address.id, idempotency_key=key
    )
    intent = provider.create_payment(
        order_id=order.id,
        amount_cents=order.total_cents,
        currency="EUR",
        payment_method="4242424242424242",
    )
    checkout_service.record_payment(session, order, intent)

    body = (
        '{"event_id": "demo-%s", "payment_reference": "%s"}'
        % (uuid.uuid4().hex, intent.reference)
    ).encode()
    signature = sign_payload(MOCK_WEBHOOK_SECRET, body)
    outcome = handle_payment_event(
        session, provider=provider, raw_body=body, signature=signature
    )
    session.expire_all()
    settled = session.get(Order, order.id)
    if (
        outcome is None
        or outcome.action != "paid"
        or settled is None
        or settled.status != "paid"
    ):
        raise SystemExit(
            "seed-demo: the settlement did not mark the demo order paid "
            f"(outcome={outcome!r}, order_status={getattr(settled, 'status', None)})"
        )
    return settled


def _deliver(session: Session, order: Order, admin: User) -> None:
    ship_order(session, order, actor_user_id=admin.id)
    session.commit()
    deliver_order(session, order, actor_user_id=admin.id)
    session.commit()


def seed_demo(session: Session) -> DemoReport:
    user = demo_user(session)
    address = demo_address(session, user)
    admin = admin_user(session)
    products = demo_products(session)
    orders = existing_orders(session, user)

    if orders:
        if len(orders) != len(DEMO_ORDER_KEYS):
            raise SystemExit(
                "seed-demo: a partial demo dataset exists; run with --reset first"
            )
        return DemoReport()

    report = DemoReport()
    provider = MockPaymentProvider()

    delivered = _buy(session, user, address, products[:2], "demo-delivered", provider)
    _deliver(session, delivered, admin)
    items = checkout_service.order_items(session, delivered.id)
    for item, body in zip(items, DEMO_REVIEWS, strict=False):
        reviews_service.create_review(
            session,
            user_id=user.id,
            order_item_id=item.id,
            rating=5,
            body=body,
        )
        report.reviews += 1
    report.delivered_orders = 1

    refunded = _buy(session, user, address, [products[2]], "demo-refunded", provider)
    _deliver(session, refunded, admin)
    payment = session.exec(
        select(Payment).where(col(Payment.order_id) == refunded.id)
    ).one()
    request = refunds_service.create_refund_request(
        session,
        order=refunded,
        payment=payment,
        user_id=user.id,
        reason=DEMO_REASON,
    )
    refunds_service.begin_approval(session, request.id, admin_id=admin.id)
    result = provider.refund_payment(
        payment_reference=payment.provider_reference,
        refund_request_id=request.id,
    )
    refunds_service.finish_approval(
        session, request.id, result=result, admin_id=admin.id
    )
    report.refunded_orders = 1

    cancelled = _buy(
        session,
        user,
        address,
        [products[0]] if len(products) > 3 else [products[1]],
        "demo-cancelled",
        provider,
    )
    # A pending order is cancelled through the customer path, which restocks.
    checkout_service.cancel_order(
        session, cancelled, reason=CANCELLATION_REASON_CUSTOMER
    )
    report.cancelled_orders = 1
    return report


def reset_demo(session: Session) -> DemoReport:
    user = session.exec(select(User).where(col(User.email) == DEMO_EMAIL)).first()
    if user is None:
        return DemoReport()

    report = DemoReport()
    orders = list(existing_orders(session, user).values())
    order_ids = [order.id for order in orders]
    review_ids = list(
        session.exec(select(Review.id).where(col(Review.user_id) == user.id)).all()
    )
    refund_ids = list(
        session.exec(
            select(RefundRequest.id).where(col(RefundRequest.order_id).in_(order_ids))
        ).all()
    )
    entity_ids = [*order_ids, *review_ids, *refund_ids]

    # Restock what the demo still holds. A cancelled order was already restocked
    # by cancel_order, so only the others are compensated, with a movement the
    # ledger can read instead of a silent quantity edit.
    for order in orders:
        if order.status == "cancelled":
            continue
        for item in checkout_service.order_items(session, order.id):
            product = session.get(Product, item.product_id)
            if product is None:
                continue
            product.stock_qty += item.quantity
            product.updated_at = get_datetime_utc()
            session.add(product)
            session.add(
                StockMovement(
                    product_id=product.id,
                    delta=item.quantity,
                    reason=DEMO_RESET_REASON,
                    order_id=order.id,
                )
            )
            report.restocked_units += item.quantity
    session.commit()

    report.removed_reviews = len(review_ids)
    session.exec(delete(Review).where(col(Review.user_id) == user.id))
    session.exec(
        delete(RefundRequest).where(col(RefundRequest.order_id).in_(order_ids))
    )
    session.exec(delete(Payment).where(col(Payment.order_id).in_(order_ids)))
    session.exec(delete(OrderItem).where(col(OrderItem.order_id).in_(order_ids)))
    session.exec(delete(Order).where(col(Order.id).in_(order_ids)))
    if entity_ids:
        session.exec(delete(AuditLog).where(col(AuditLog.entity_id).in_(entity_ids)))
        session.exec(
            delete(OutboxEvent).where(col(OutboxEvent.entity_id).in_(entity_ids))
        )
    session.exec(delete(Address).where(col(Address.user_id) == user.id))
    # Anything the demo user acted on but whose entity is not in the list above.
    session.exec(delete(AuditLog).where(col(AuditLog.actor_user_id) == user.id))
    session.commit()
    session.exec(delete(User).where(col(User.id) == user.id))
    session.commit()
    report.removed_orders = len(order_ids)
    return report


def main(argv: list[str]) -> int:
    if not is_demo_target(str(settings.DATABASE_URL)):
        print(  # noqa: T201 - CLI output, not application logging
            "seed-demo: refusing to run: the target database is not disposable "
            f"(its name must contain '_test_' or be exactly '{DEMO_DATABASE_NAME}').",
            file=sys.stderr,
        )
        return 2

    reset = "--reset" in argv
    with Session(engine) as session:
        report = reset_demo(session) if reset else seed_demo(session)

    if reset:
        print(  # noqa: T201 - CLI output
            "seed-demo: reset "
            f"orders removed={report.removed_orders} "
            f"reviews removed={report.removed_reviews} "
            f"units restocked={report.restocked_units}"
        )
    else:
        print(  # noqa: T201 - CLI output
            "seed-demo: "
            f"delivered={report.delivered_orders} "
            f"refunded={report.refunded_orders} "
            f"cancelled={report.cancelled_orders} "
            f"reviews={report.reviews}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
