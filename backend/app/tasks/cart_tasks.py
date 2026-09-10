"""Celery beat tasks for cart-related reminders.

Abandoned-cart reminders are Phase 3 (Master Plan WP21) — this module is
scaffolded now per WP01-T04 so the beat schedule can enable it later without
any wiring changes, but the task itself is not implemented or scheduled yet.
"""
from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.cart_tasks.send_abandoned_cart_reminders")
def send_abandoned_cart_reminders() -> None:
    """Phase 3 — not implemented in v1. See Master Plan WP21."""
    raise NotImplementedError("Abandoned-cart reminders are Phase 3 scope (Master Plan WP21).")
