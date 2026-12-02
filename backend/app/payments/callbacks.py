"""Transport for provider callbacks.

The mock provider posts its own signed webhook back to the shop, mirroring what a
real provider does asynchronously. This module touches no database or ORM code
(see ``tests/payments/test_boundary.py``): it only signs a body and makes one
HTTP request, so it can never be handed a database session.

A failed delivery returns ``False`` rather than raising: the caller's checkout
already committed, and the order is meant to stay pending for the expiry worker.
"""

import json
import urllib.error
import urllib.request
from typing import Protocol

from app.payments.signatures import WEBHOOK_SIGNATURE_HEADER, sign_payload

DEFAULT_TIMEOUT_SECONDS = 5.0


class WebhookTransport(Protocol):
    """What the mock needs to deliver one signed callback."""

    def post(self, url: str, body: bytes, signature: str) -> bool: ...


def build_body(event_id: str, payment_reference: str) -> bytes:
    """The JSON body the webhook route expects."""
    return json.dumps(
        {"event_id": event_id, "payment_reference": payment_reference}
    ).encode()


class HttpWebhookTransport:
    """POST a signed body with the standard library, with a short timeout."""

    def __init__(self, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._timeout = timeout_seconds

    def post(self, url: str, body: bytes, signature: str) -> bool:
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                WEBHOOK_SIGNATURE_HEADER: signature,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                status_code = int(response.status)
                return 200 <= status_code < 300
        except urllib.error.URLError, OSError, TimeoutError:
            return False


__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "HttpWebhookTransport",
    "WebhookTransport",
    "build_body",
    "sign_payload",
]
