"""Celery beat task — auto-expiry of unpaid prepaid orders (F70).

Runs periodically off celery_app.py's beat_schedule. This task itself
does no order logic — it opens its own worker-owned DB session (Celery
beat/worker never gets FastAPI's request-scoped one) and delegates the
scan + per-order cancellation to orders/service.py::expire_stale_placed_
orders, same split as cart_tasks.py delegating to cart/service.py.
"""
from app.core.logging import get_logger
from app.db import session as db_session_module
from app.modules.orders import service as orders_service
from app.tasks.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.order_tasks.expire_stale_orders")
def expire_stale_orders() -> None:
    db = db_session_module.SessionLocal()
    try:
        expired = orders_service.expire_stale_placed_orders(db)
        logger.info("stale_orders_expired", extra={"count": expired})
    finally:
        db.close()
