"""Provider webhook endpoint.

No authentication dependency: the HMAC signature is the authentication. The raw
body must be verified exactly as received, so it is captured by a dependency
before FastAPI parses it.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.deps import SessionDep
from app.orders.payment_webhooks import (
    InvalidPayload,
    InvalidSignature,
    handle_payment_event,
)
from app.payments.deps import PaymentProviderDep
from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


async def read_raw_body(request: Request) -> bytes:
    return await request.body()


RawBody = Annotated[bytes, Depends(read_raw_body)]
SignatureHeader = Annotated[str | None, Header(alias=WEBHOOK_SIGNATURE_HEADER)]


@router.post("/payments")
def payments_webhook(
    *,
    session: SessionDep,
    provider: PaymentProviderDep,
    raw_body: RawBody,
    signature: SignatureHeader = None,
) -> Any:
    """Settle one provider payment event exactly once."""
    try:
        outcome = handle_payment_event(
            session,
            provider=provider,
            raw_body=raw_body,
            signature=signature,
        )
    except InvalidSignature as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except InvalidPayload as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc

    return {"status": outcome.status, "action": outcome.action}
