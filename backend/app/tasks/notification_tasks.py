"""Celery tasks for WhatsApp + email sends.

Filled in fully by WP07 (Notifications). Placeholder here so WP01's Celery
wiring has something real to import and round-trip against.
"""
from app.core.logging import get_logger
from app.tasks.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.notification_tasks.send_whatsapp_template", bind=True, max_retries=3)
def send_whatsapp_template(self, *, to: str, template_name: str, params: dict) -> None:
    """Send a pre-approved WhatsApp template message. A failure here must
    never propagate back into the request/response cycle that queued it
    (Reconciled Spec, WhatsApp flow) — implemented fully in WP07."""
    logger.info("whatsapp_send_stub", extra={"to": to, "template_name": template_name})
