"""Celery application + beat schedule.

Ref: Master Plan WP01-T04. All external-side-effect sends (WhatsApp, email)
go through Celery so a provider hiccup never blocks an order/payment
response (Reconciled Spec, WhatsApp — Notification-Only Flow).
"""
from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "fashion_store",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.notification_tasks",
        "app.tasks.cart_tasks",
        "app.tasks.marketing_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # In tests, `.delay()` runs the task inline instead of requiring a real
    # broker connection/worker process.
    task_always_eager=(settings.ENVIRONMENT == "test"),
    task_eager_propagates=(settings.ENVIRONMENT == "test"),
)

# Phase 3 (abandoned_cart) task is scaffolded but not enabled by default —
# see Master Plan §5 WP21 and Reconciled Spec Build Phasing, Phase 3.
celery_app.conf.beat_schedule = {
    # "abandoned-cart-reminder": {
    #     "task": "app.tasks.cart_tasks.send_abandoned_cart_reminders",
    #     "schedule": crontab(minute=0, hour="*/2"),
    # },
}


@celery_app.task(name="app.tasks.celery_app.ping")
def ping() -> str:
    """Trivial round-trip task used by WP01-T04's done-when check and by
    CI/smoke tests to confirm the broker is reachable end to end."""
    return "pong"
