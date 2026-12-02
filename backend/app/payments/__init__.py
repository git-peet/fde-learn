"""Payment provider boundary.

Design rule: **the provider is never called while a database transaction is
open.** Checkout commits the pending order first, calls the provider outside any
transaction, and persists the provider result in a new transaction; webhooks and
refunds follow the same shape.

This package deliberately imports no database or ORM code. ``tests/payments/
test_boundary.py`` asserts that, so a caller cannot pass a session into the
provider and accidentally hold row locks across the call.

The concrete provider is selected here; a real provider would be configured by
settings, which this package does not do yet.
"""

from app.payments.base import PaymentProvider
from app.payments.mock import MockPaymentProvider

_provider: PaymentProvider = MockPaymentProvider()


def get_payment_provider() -> PaymentProvider:
    """Return the process-wide provider (a mock for now)."""
    return _provider
