"""The authenticated user's server-side cart.

Design notes:

- ``GET /cart`` never mutates: without an open cart it returns a synthetic empty
  payload with ``id: null``. The cart row is created by the first write.
- Prices come from the product table at read time; checkout freezes them later.
- Stock is advisory here. Only an inactive product is refused.
- Applying a coupon stores ``cart.coupon_id``; ``coupon.used_count`` is never
  incremented here. Checkout (Phase 3) owns the guarded reservation.
"""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.api.deps import CurrentUser, SessionDep
from app.catalog.models import Product
from app.models import get_datetime_utc
from app.shop.coupons import COUPON_PROBLEMS, coupon_problem
from app.shop.models import (
    CART_STATUS_OPEN,
    MAX_CART_ITEM_QUANTITY,
    Cart,
    CartItem,
    Coupon,
)
from app.shop.pricing import cart_totals, line_total_cents
from app.shop.schemas import (
    CartItemCreate,
    CartItemPublic,
    CartItemUpdate,
    CartPublic,
    CouponApply,
    CouponPublic,
)

router = APIRouter(prefix="/cart", tags=["cart"])


def _empty_cart() -> CartPublic:
    return CartPublic(
        id=None,
        status=CART_STATUS_OPEN,
        items=[],
        item_count=0,
        subtotal_cents=0,
        discount_cents=0,
        total_cents=0,
        coupon=None,
    )


def _open_cart(session: Session, user_id: uuid.UUID) -> Cart | None:
    return session.exec(
        select(Cart).where(
            col(Cart.user_id) == user_id, col(Cart.status) == CART_STATUS_OPEN
        )
    ).first()


def _get_or_create_cart(session: Session, user_id: uuid.UUID) -> Cart:
    """Return the open cart, creating it once even if requests race."""
    cart = _open_cart(session, user_id)
    if cart is not None:
        return cart

    cart = Cart(user_id=user_id)
    session.add(cart)
    try:
        session.commit()
    except IntegrityError:
        # The partial unique index rejected a concurrent insert; reuse the winner.
        session.rollback()
        existing = _open_cart(session, user_id)
        if existing is None:
            raise
        return existing
    session.refresh(cart)
    return cart


def _cart_payload(session: Session, cart: Cart | None) -> CartPublic:
    if cart is None:
        return _empty_cart()

    items = session.exec(
        select(CartItem)
        .where(col(CartItem.cart_id) == cart.id)
        .order_by(col(CartItem.created_at), col(CartItem.id))
    ).all()
    product_ids = [item.product_id for item in items]
    products: dict[uuid.UUID, Product] = {}
    if product_ids:
        products = {
            product.id: product
            for product in session.exec(
                select(Product).where(col(Product.id).in_(product_ids))
            ).all()
        }

    item_payloads: list[CartItemPublic] = []
    lines: list[tuple[int, int]] = []
    for item in items:
        product = products.get(item.product_id)
        if product is None:  # pragma: no cover - the FK prevents this
            continue
        lines.append((product.price_cents, item.quantity))
        item_payloads.append(
            CartItemPublic(
                id=item.id,
                product_id=product.id,
                name=product.name,
                slug=product.slug,
                unit_price_cents=product.price_cents,
                quantity=item.quantity,
                line_total_cents=line_total_cents(product.price_cents, item.quantity),
                stock_qty=product.stock_qty,
                is_active=product.is_active,
            )
        )

    coupon = session.get(Coupon, cart.coupon_id) if cart.coupon_id else None
    totals = cart_totals(lines, coupon)

    return CartPublic(
        id=cart.id,
        status=cart.status,
        items=item_payloads,
        item_count=sum(item.quantity for item in item_payloads),
        subtotal_cents=totals.subtotal_cents,
        discount_cents=totals.discount_cents,
        total_cents=totals.total_cents,
        coupon=CouponPublic.model_validate(coupon) if coupon else None,
    )


def _owned_cart_item(
    session: Session, user_id: uuid.UUID, item_id: uuid.UUID
) -> tuple[Cart, CartItem]:
    cart = _open_cart(session, user_id)
    item = session.get(CartItem, item_id)
    if cart is None or item is None or item.cart_id != cart.id:
        raise HTTPException(status_code=404, detail="Cart item not found")
    return cart, item


@router.get("/", response_model=CartPublic)
def read_cart(session: SessionDep, current_user: CurrentUser) -> Any:
    """Return the open cart, or an empty placeholder. Never creates a row."""
    return _cart_payload(session, _open_cart(session, current_user.id))


@router.post("/items", response_model=CartPublic)
def add_cart_item(
    *, session: SessionDep, current_user: CurrentUser, item_in: CartItemCreate
) -> Any:
    """Add a product to the cart, or raise its quantity."""
    product = session.get(Product, item_in.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if not product.is_active:
        raise HTTPException(status_code=409, detail="This product is not available")

    cart = _get_or_create_cart(session, current_user.id)
    existing = session.exec(
        select(CartItem).where(
            col(CartItem.cart_id) == cart.id,
            col(CartItem.product_id) == product.id,
        )
    ).first()

    if existing is None:
        session.add(
            CartItem(
                cart_id=cart.id,
                product_id=product.id,
                quantity=item_in.quantity,
            )
        )
    else:
        new_quantity = existing.quantity + item_in.quantity
        if new_quantity > MAX_CART_ITEM_QUANTITY:
            raise HTTPException(
                status_code=409,
                detail=(f"A cart line cannot exceed {MAX_CART_ITEM_QUANTITY} units"),
            )
        existing.quantity = new_quantity
        existing.updated_at = get_datetime_utc()
        session.add(existing)

    cart.updated_at = get_datetime_utc()
    session.add(cart)
    session.commit()
    return _cart_payload(session, cart)


@router.patch("/items/{item_id}", response_model=CartPublic)
def update_cart_item(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    item_id: uuid.UUID,
    item_in: CartItemUpdate,
) -> Any:
    """Set the quantity of one cart line."""
    cart, item = _owned_cart_item(session, current_user.id, item_id)
    item.quantity = item_in.quantity
    item.updated_at = get_datetime_utc()
    cart.updated_at = get_datetime_utc()
    session.add(item)
    session.add(cart)
    session.commit()
    return _cart_payload(session, cart)


@router.delete("/items/{item_id}", response_model=CartPublic)
def delete_cart_item(
    *, session: SessionDep, current_user: CurrentUser, item_id: uuid.UUID
) -> Any:
    """Remove one cart line."""
    cart, item = _owned_cart_item(session, current_user.id, item_id)
    session.delete(item)
    cart.updated_at = get_datetime_utc()
    session.add(cart)
    session.commit()
    return _cart_payload(session, cart)


@router.post("/coupon", response_model=CartPublic)
def apply_coupon(
    *, session: SessionDep, current_user: CurrentUser, coupon_in: CouponApply
) -> Any:
    """Attach a coupon code to the cart. Does not reserve a use."""
    coupon = session.exec(
        select(Coupon).where(col(Coupon.code) == coupon_in.code)
    ).first()
    if coupon is None:
        raise HTTPException(status_code=400, detail="Unknown coupon code")

    problem = coupon_problem(coupon, get_datetime_utc())
    if problem is not None:
        raise HTTPException(status_code=409, detail=COUPON_PROBLEMS[problem])

    cart = _get_or_create_cart(session, current_user.id)
    cart.coupon_id = coupon.id
    cart.updated_at = get_datetime_utc()
    session.add(cart)
    session.commit()
    return _cart_payload(session, cart)


@router.delete("/coupon", response_model=CartPublic)
def remove_coupon(session: SessionDep, current_user: CurrentUser) -> Any:
    """Detach the coupon from the cart."""
    cart = _open_cart(session, current_user.id)
    if cart is None:
        return _empty_cart()

    cart.coupon_id = None
    cart.updated_at = get_datetime_utc()
    session.add(cart)
    session.commit()
    return _cart_payload(session, cart)
