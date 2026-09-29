"""Celery tasks for WhatsApp + email sends.

Ref: Master Plan WP07-T38 — "API failure never blocks an order/payment
response." Every call site queues this via `.delay()` and moves on; this
task runs entirely in the Celery worker, with its own DB session (Celery
tasks don't get FastAPI's request-scoped one).
"""
from app.core.logging import get_logger
from app.db import session as db_session_module
from app.modules.notifications import client as email_client
from app.modules.notifications import service as email_service
from app.modules.notifications.client import EmailSendError
from app.modules.whatsapp import client as whatsapp_client
from app.modules.whatsapp import service as whatsapp_service
from app.modules.whatsapp.client import WhatsAppNotConfiguredError, WhatsAppSendError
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
            customer_id=customer_id, order_id=order_id, celery_task_id=self.request.id,
        )
    except WhatsAppNotConfiguredError:
        # Missing credentials never fix themselves between retries — the
        # log row is already FAILED; just say why, once.
        logger.error("whatsapp_not_configured", extra={"template_name": template_name})
    except WhatsAppSendError as exc:
        if template_name == "otp_code":
            # A pentest pass found the shared 3-retries/30s-backoff
            # policy could redeliver a login OTP up to 90s late — long
            # enough that the shopper, seeing nothing arrive, requests a
            # fresh OTP in the meantime. `verify_otp` only ever checks
            # the single newest unconsumed OTPVerification row, so the
            # stale retry's code no longer verifies once it does arrive,
            # which just reads as "the code doesn't work" to whoever
            # tries it. A short, single retry keeps genuine transient
            # blips covered while shrinking that window, since an OTP is
            # short-lived (OTP_EXPIRE_SECONDS) and easily re-requested
            # unlike every other template this task sends.
            raise self.retry(exc=exc, max_retries=1, countdown=5) from exc
        raise self.retry(exc=exc) from exc
    except ValueError:
        # Unregistered template or missing param — a caller bug, not a
        # transient failure, so retrying won't fix it. Raised before
        # `whatsapp_service.send_template` writes any log row, so this is
        # the only record of it.
        logger.exception("whatsapp_send_bad_request", extra={"template_name": template_name})
    finally:
        db.close()


@celery_app.task(
    name="app.tasks.notification_tasks.send_email_template",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
)
def send_email_template(
    self,
    *,
    to: str,
    template_name: str,
    context: dict,
    customer_id: str | None = None,
    order_id: str | None = None,
    attach_invoice: bool = False,
) -> None:
    """Module 4.6 — email as the secondary/backup channel alongside
    WhatsApp. `attach_invoice` regenerates the invoice PDF fresh in this
    worker from `order_id` rather than the caller passing PDF bytes
    through the Celery broker as a task argument — keeps the queued
    payload small and means the attached PDF can never drift from
    whatever orders/documents.py currently renders (same reasoning as
    TAX-2/TAX-3's shared-computation pattern elsewhere in this codebase).
    """
    db = db_session_module.SessionLocal()
    try:
        attachments = None
        if attach_invoice and order_id:
            # Imported here, not at module top level: orders/service.py
            # imports orders/notifications.py imports this module, so a
            # top-level `from app.modules.orders import documents` here
            # would be a circular import back to this exact file.
            from app.modules.orders import documents as order_documents
            from app.modules.orders import service as order_service

            order = order_service.get_order_or_404(db, order_id)
            pdf_bytes = order_documents.render_invoice_pdf(db, order)
            attachments = [(f"invoice-{order_id}.pdf", pdf_bytes, "pdf")]

        email_service.send_email(
            db, email_client.get_email_client(), to_email=to, template_name=template_name, context=context,
            customer_id=customer_id, order_id=order_id, attachments=attachments, celery_task_id=self.request.id,
        )
    except EmailSendError as exc:
        raise self.retry(exc=exc) from exc
    except ValueError:
        # Unregistered template or a subject_template missing a context
        # key — a caller bug, not a transient failure.
        logger.exception("email_send_bad_request", extra={"template_name": template_name})
    finally:
        db.close()
