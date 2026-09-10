"""Celery tasks for WhatsApp + email sends.

Ref: Master Plan WP07-T38 — "API failure never blocks an order/payment
response." Every call site queues this via `.delay()` and moves on; this
task runs entirely in the Celery worker, with its own DB session (Celery
tasks don't get FastAPI's request-scoped one).
"""
from app.core.logging import get_logger
from app.db import session as db_session_module
from app.modules.whatsapp import client as whatsapp_client
from app.modules.whatsapp import service as whatsapp_service
from app.modules.whatsapp.client import WhatsAppSendError
from app.tasks.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(
    name="app.tasks.notification_tasks.send_whatsapp_template",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
)
def send_whatsapp_template(
    self,
    *,
    to: str,
    template_name: str,
    params: dict,
    customer_id: str | None = None,
    order_id: str | None = None,
) -> None:
    """Send a pre-approved WhatsApp template message. Transient failures
    (network blips, a temporary 5xx from Meta) get retried a few times;
    a bad template name or missing param is a caller bug, logged and
    dropped rather than retried forever."""
    # Both looked up as module attributes rather than imported by name, so
    # a test's monkeypatch (of `db_session_module.SessionLocal` — see
    # tests/conftest.py's `db_session` fixture — and of
    # `whatsapp_client.get_whatsapp_client`) takes effect here. An
    # `from x import y` binding would freeze the reference at import time,
    # same as `get_redis`'s call sites deliberately avoid elsewhere.
    db = db_session_module.SessionLocal()
    try:
        whatsapp_service.send_template(
            db, whatsapp_client.get_whatsapp_client(), to_phone=to, template_name=template_name, params=params,
            customer_id=customer_id, order_id=order_id,
        )
    except WhatsAppSendError as exc:
        raise self.retry(exc=exc) from exc
    except ValueError:
        # Unregistered template or missing param — a caller bug, not a
        # transient failure, so retrying won't fix it. Raised before
        # `whatsapp_service.send_template` writes any log row, so this is
        # the only record of it.
        logger.exception("whatsapp_send_bad_request", extra={"template_name": template_name})
    finally:
        db.close()
