from fastapi import APIRouter

from app.api.routes import (
    addresses,
    admin_catalog,
    admin_events,
    admin_orders,
    admin_refunds,
    admin_reviews,
    cart,
    catalog,
    checkout,
    items,
    login,
    orders,
    private,
    reviews,
    users,
    utils,
    webhooks,
)
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)
api_router.include_router(items.router)
api_router.include_router(catalog.router)
api_router.include_router(admin_catalog.router)
api_router.include_router(admin_orders.router)
api_router.include_router(admin_refunds.router)
api_router.include_router(admin_reviews.router)
api_router.include_router(reviews.router)
api_router.include_router(admin_events.router)
api_router.include_router(addresses.router)
api_router.include_router(cart.router)
api_router.include_router(checkout.router)
api_router.include_router(orders.router)
api_router.include_router(webhooks.router)


if settings.FASTAPI_ENV == "development":
    api_router.include_router(private.router)
