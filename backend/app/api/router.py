"""Top-level API router — aggregates every module's router.

Each module owns its own `router.py` (FastAPI APIRouter) and is included
here as it's built out, WP by WP. Keeping this file as the single place new
module routers get wired in matches the flat, per-domain module layout in
the Reconciled Spec's Technical Architecture section.
"""
from fastapi import APIRouter

from app.modules.analytics.router import router as analytics_router
from app.modules.audit.router import router as audit_router
from app.modules.cart.router import router as cart_router
from app.modules.cms.router import router as cms_router
from app.modules.compliance.router import router as compliance_router
from app.modules.coupons.router import router as coupons_router
from app.modules.customers.router import router as customers_router
from app.modules.logistics.router import router as logistics_router
from app.modules.marketing.router import router as marketing_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.products.router import router as products_router
from app.modules.reporting.router import router as reporting_router
from app.modules.returns.router import router as returns_router
from app.modules.reviews.router import router as reviews_router
from app.modules.settings.router import router as settings_router
from app.modules.staff.router import router as staff_router
from app.modules.wallet.router import router as wallet_router
from app.modules.whatsapp.router import router as whatsapp_router
from app.modules.wishlist.router import router as wishlist_router

api_router = APIRouter()

api_router.include_router(settings_router)
api_router.include_router(staff_router)
api_router.include_router(audit_router)
api_router.include_router(customers_router)
api_router.include_router(products_router)
api_router.include_router(cart_router)
api_router.include_router(coupons_router)
api_router.include_router(orders_router)
api_router.include_router(payments_router)
api_router.include_router(reporting_router)
api_router.include_router(logistics_router)
api_router.include_router(returns_router)
api_router.include_router(wallet_router)
api_router.include_router(reviews_router)
api_router.include_router(wishlist_router)
api_router.include_router(cms_router)
api_router.include_router(compliance_router)
api_router.include_router(marketing_router)
api_router.include_router(analytics_router)
api_router.include_router(whatsapp_router)
