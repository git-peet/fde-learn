"""Checkout: turn the caller's cart into a pending order and start payment.

Two-phase by design: the reservation transaction commits before the payment
provider is called, so no row lock is held across that call (see
``app/payments`` and the active rule in ``docs/ARCHITECTURE.md``).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, SessionDep
from app.orders import checkout as service
from app.orders.models import ORDER_STATUS_PENDING, Order
from app.orders.schemas import CheckoutRequest, CheckoutResult
from app.payments.base import PaymentProvider
from app.payments.deps import PaymentProviderDep

router = APIRouter(tags=["checkout"])


def _result(session: SessionDep, order: Order) -> CheckoutResult:
    payment = service.payment_for_order(session, order.id)
    return CheckoutResult(
        order=service.order_payload(session, order),
        payment=service.payment_payload(payment) if payment else None,
    )


def _start_payment(
    *,
    session: SessionDep,
    order: Order,
    provider: PaymentProvider,
    payment_method: str,
    response: Response,
) -> CheckoutResult:
    """Call the provider outside any transaction, then settle in transaction 2."""
    try:
        intent = provider.create_payment(
            order_id=order.id,
            amount_cents=order.total_cents,
            currency="EUR",
            payment_method=payment_method,
        )
    except Exception as exc:  # any provider failure must not leave a reservation
        service.cancel_order(session, order)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "The payment could not be started, so the order was cancelled "
                "and your stock and coupon were released."
            ),
        ) from exc

    recorded = True
    try:
        service.record_payment(session, order, intent)
    except IntegrityError as exc:
        session.rollback()
        if service.payment_for_order(session, order.id) is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The payment could not be recorded; please retry.",
            ) from exc
        response.status_code = status.HTTP_200_OK
        recorded = False

    if recorded:
        # Transaction 2 is committed; the mock provider may now deliver its own
        # signed webhook. A failure here is logged by the provider and ignored.
        service.deliver_confirmation_if_supported(provider, intent)
        session.refresh(order)

    return _result(session, order)


@router.post(
    "/checkout", response_model=CheckoutResult, status_code=status.HTTP_201_CREATED
)
def checkout(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    provider: PaymentProviderDep,
    payload: CheckoutRequest,
    response: Response,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=64)
    ],
) -> Any:
    """Create a pending order for the cart and start its payment."""
    existing = service.find_order_by_key(session, current_user.id, idempotency_key)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        if (
            existing.status != ORDER_STATUS_PENDING
            or service.payment_for_order(session, existing.id) is not None
        ):
            return _result(session, existing)
        # Pending without a payment: resume after a crash.
        return _start_payment(
            session=session,
            order=existing,
            provider=provider,
            payment_method=payload.payment_method,
            response=response,
        )

    try:
        order = service.begin_order(
            session,
            user_id=current_user.id,
            address_id=payload.address_id,
            idempotency_key=idempotency_key,
        )
    except service.OrderNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except service.CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except IntegrityError as exc:
        # A concurrent request won the idempotency race; replay its order.
        winner = service.find_order_by_key(session, current_user.id, idempotency_key)
        if winner is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The checkout could not be completed; please retry.",
            ) from exc
        response.status_code = status.HTTP_200_OK
        if (
            winner.status != ORDER_STATUS_PENDING
            or service.payment_for_order(session, winner.id) is not None
        ):
            return _result(session, winner)
        return _start_payment(
            session=session,
            order=winner,
            provider=provider,
            payment_method=payload.payment_method,
            response=response,
        )

    return _start_payment(
        session=session,
        order=order,
        provider=provider,
        payment_method=payload.payment_method,
        response=response,
    )
