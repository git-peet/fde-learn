"""FastAPI dependency for the payment provider.

Tests override ``get_payment_provider`` through ``app.dependency_overrides`` to
force provider failures; production code resolves the process-wide mock.
"""

from typing import Annotated

from fastapi import Depends

from app.payments import get_payment_provider
from app.payments.base import PaymentProvider

PaymentProviderDep = Annotated[PaymentProvider, Depends(get_payment_provider)]
