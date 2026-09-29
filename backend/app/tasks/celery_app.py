"""Celery application + beat schedule.

Ref: Master Plan WP01-T04. All external-side-effect sends (WhatsApp, email)
go through Celery so a provider hiccup never blocks an order/payment
response (Reconciled Spec, WhatsApp — Notification-Only Flow).
"""
from celery import Celery
from celery.schedules import crontab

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
        "app.tasks.order_tasks",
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
    # A pentest pass found the Redis transport's default 1-hour
    # visibility timeout meant a broadcast scheduled further out than an
    # hour (queue_broadcast_send's own `apply_async(eta=...)`) got
    # silently redelivered to a second worker at the 1-hour mark, well
    # before its actual eta — both workers then sat waiting for the same
    # eta and both fired at once. marketing/service.py's own atomic
    # SCHEDULED->SENDING claim is what actually prevents the resulting
    # double-send; this just keeps ordinary redelivery from happening in
    # the first place for anything scheduled within a business day.
    broker_transport_options={"visibility_timeout": 86400},
    result_backend_transport_options={"visibility_timeout": 86400},
    # In tests, `.delay()` runs the task inline instead of requiring a real
    # broker connection/worker process.
    task_always_eager=(settings.ENVIRONMENT == "test"),
    task_eager_propagates=(settings.ENVIRONMENT == "test"),
)

# Master Plan WP21 — the abandoned-cart scan runs every 2 hours; paired
# with cart/service.py's ABANDONMENT_IDLE_HOURS=3, an idle cart typically
# gets its one reminder on the first or second scan after it goes idle.
# Only takes effect for a deployment actually running `celery ... beat`;
# no-op for the API/worker processes and for the test suite.
celery_app.conf.beat_schedule = {
    "abandoned-cart-reminder": {
        "task": "app.tasks.cart_tasks.send_abandoned_cart_reminders",
        "schedule": crontab(minute=0, hour="*/2"),
    },
    # F70 — paired with settings.ORDER_PAYMENT_TIMEOUT_MINUTES=30; a
    # 5-minute scan interval keeps the worst-case delay before an eligible
    # order's stock is actually released comfortably under an hour.
    "expire-stale-orders": {
        "task": "app.tasks.order_tasks.expire_stale_orders",
        "schedule": crontab(minute="*/5"),
    },
    # F70 — paired with marketing/service.py's own STALE_SENDING_MINUTES=15.
    "resume-stuck-broadcasts": {
        "task": "app.tasks.marketing_tasks.resume_stuck_broadcasts",
        "schedule": crontab(minute="*/5"),
    },
}


@celery_app.task(name="app.tasks.celery_app.ping")
def ping() -> str:
    """Trivial round-trip task used by WP01-T04's done-when check and by
    CI/smoke tests to confirm the broker is reachable end to end."""
    return "pong"
