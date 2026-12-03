"""Request/response schemas for checkout and orders."""

import uuid
from datetime import datetime

from pydantic import model_validator
from sqlmodel import Field, SQLModel


class CheckoutRequest(SQLModel):
    """What the client may send: an address and a payment method.

    No money is accepted from the client; totals are computed server-side.
    """

    address_id: uuid.UUID
    payment_method: str = Field(min_length=1, max_length=64)


class ShippingAddressPublic(SQLModel):
    """The address snapshot stored on the order."""

    full_name: str
    line1: str
    line2: str | None = None
    city: str
    postal_code: str
    country: str


class OrderItemPublic(SQLModel):
    id: uuid.UUID
    product_id: uuid.UUID
    name: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int


class PaymentPublic(SQLModel):
    """What the caller may see about the payment attempt."""

    reference: str
    status: str
    amount_cents: int
    currency: str


class OrderPublic(SQLModel):
    id: uuid.UUID
    status: str
    subtotal_cents: int
    discount_cents: int
    shipping_cents: int
    total_cents: int
    coupon_code: str | None = None
    shipping_address: ShippingAddressPublic
    items: list[OrderItemPublic]
    created_at: datetime
    # Set for orders the opt-in demo seed created. Derived from the demo
    # idempotency keys rather than stored, so no schema change is needed.
    demo: bool = False
    idempotency_key: str = Field(default="", exclude=True)

    @model_validator(mode="after")
    def _mark_demo(self) -> "OrderPublic":
        self.demo = self.idempotency_key.startswith("demo-")
        return self


class OrderTimelineEntryPublic(SQLModel):
    """One published step in an order's life, derived from its outbox rows."""

    event_type: str
    created_at: datetime


class OrderDetailPublic(OrderPublic):
    """The single-order view: the order plus what has happened to it so far."""

    timeline: list[OrderTimelineEntryPublic] = Field(default_factory=list)


class OrderAdminPublic(OrderPublic):
    """An order as an administrator sees it: the customer is part of the view."""

    user_id: uuid.UUID
    user_email: str


class CheckoutResult(SQLModel):
    """An order plus, when one exists, its payment attempt."""

    order: OrderPublic
    payment: PaymentPublic | None = None
