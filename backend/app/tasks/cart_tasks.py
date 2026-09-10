"""Celery beat task for abandoned-cart reminders — Master Plan WP21.

Runs periodically off celery_app.py's beat_schedule (every 2 hours,
already scaffolded since WP01-T04). This task itself does no sending —
it opens its own worker-owned DB session (Celery beat/worker never gets
FastAPI's request-scoped one) and delegates the scan + per-cart send to
cart/service.py::send_abandoned_cart_reminders, same split as
marketing_tasks.py delegating to marketing/service.py.
"""
from app.core.logging import get_logger
from app.db import session as db_session_module
from app.modules.cart import service as cart_service
from app.tasks.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.cart_tasks.send_abandoned_cart_reminders")
def send_abandoned_cart_reminders() -> None:
    db = db_session_module.SessionLocal()
    try:
        sent = cart_service.send_abandoned_cart_reminders(db)
        logger.info("abandoned_cart_reminders_sent", extra={"count": sent})
    finally:
        db.close()
