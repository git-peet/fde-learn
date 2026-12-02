"""HMAC helpers for provider webhook signatures.

These functions touch no database or ORM code, so they stay inside the
provider layer's import boundary (see ``tests/payments/test_boundary.py``).

The header carries ``sha256=<hex>``. Verification compares in constant time and
treats a missing, empty or malformed header as invalid.
"""

import hashlib
import hmac

WEBHOOK_SIGNATURE_HEADER = "X-Mock-Signature"
ALGORITHM_PREFIX = "sha256="


def sign_payload(secret: str, raw_body: bytes) -> str:
    """Return the header value a provider would send for this body."""
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"{ALGORITHM_PREFIX}{digest}"


def verify_signature(secret: str, raw_body: bytes, header_value: str | None) -> bool:
    """True only when the header matches the body's signature."""
    if not secret or not header_value:
        return False
    if not header_value.startswith(ALGORITHM_PREFIX):
        return False
    expected = sign_payload(secret, raw_body)
    return hmac.compare_digest(expected, header_value)
