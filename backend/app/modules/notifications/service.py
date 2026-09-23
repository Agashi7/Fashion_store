"""Email send orchestration: renders the template, calls the SMTP
client, and logs the outcome to `email_logs` — regardless of success or
failure. Mirrors whatsapp/service.py's structure (WP07) exactly.

Ref: Master Plan WP19-done-when — "API failure never blocks an order/
payment response," same principle as WhatsApp (WP07-T38). This module
runs entirely inside the Celery task, off the request/response path; a
raised `EmailSendError` here becomes a FAILED log row and a Celery
retry, never an error surfaced to whoever queued the send.
"""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.modules.customers.models import Customer
from app.modules.notifications.client import EmailSender, EmailSendError
from app.modules.notifications.models import EmailLog, EmailStatus
from app.modules.notifications.templates import get_email_template_spec

logger = get_logger(__name__)

# Deliberately no dependency on orders/settings here (unlike, say,
# compliance/service.py importing orders.models freely): this module
# only renders+sends+logs a template given an already-built context
# dict, mirroring whatsapp/service.py's send_template — the caller
# (orders/notifications.py, returns/service.py) builds that dict, since
# it already has the Order in hand. Reaching into orders.service from
# here would loop straight back: orders/service.py imports
# orders/notifications.py imports app.tasks.notification_tasks imports
# this module.

# Same shared app/templates/ directory WP08's PDF documents render from
# (orders/documents.py), just a level up since this module isn't nested
# a directory as deep — email content lives under its own email/ subdir
# there so it doesn't get mixed up with the PDF templates at that dir's
# top level.
_TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent / "templates"
_env = Environment(loader=FileSystemLoader(_TEMPLATES_DIR), autoescape=True)


def send_email(
    db: Session,
    client: EmailSender,
    *,
    to_email: str,
    template_name: str,
    context: dict,
    customer_id: str | None = None,
    order_id: str | None = None,
    attachments: list[tuple[str, bytes, str]] | None = None,
    celery_task_id: str | None = None,
) -> EmailLog | None:
    spec = get_email_template_spec(template_name)  # raises ValueError for an unregistered name — a caller bug, not a send failure

    if celery_task_id is not None:
        # See whatsapp/service.py::send_template's identical comment —
        # a redelivered Celery task (broker at-least-once delivery)
        # otherwise sent the same email twice with no dedup at all.
        already_sent = db.execute(
            select(EmailLog).where(EmailLog.celery_task_id == celery_task_id, EmailLog.status == EmailStatus.SENT)
        ).scalar_one_or_none()
        if already_sent is not None:
            logger.info("email_send_skipped_duplicate_task", extra={"celery_task_id": celery_task_id})
            return already_sent

    if customer_id is not None:
        # See whatsapp/service.py::send_template's identical comment —
        # a queued send otherwise still went out using the email baked
        # into the task's own arguments even after the account had
        # since been anonymised/deactivated, since nothing re-checked
        # account status at send time.
        customer = db.get(Customer, customer_id)
        if customer is None or not customer.is_active:
            logger.info(
                "email_send_skipped_inactive_customer",
                extra={"customer_id": customer_id, "template_name": template_name},
            )
            return None
        if customer.email:
            to_email = customer.email

    try:
        subject = spec.subject_template.format(**context)
    except KeyError as exc:
        # A missing context key is a caller bug, same contract as
        # whatsapp/service.py's explicit missing-param ValueError — not
        # wrapped in a try/except there because it builds that check from
        # a declared param_keys list; a subject_template's fields aren't
        # separately declared, so this catches the str.format() KeyError
        # directly instead. (Jinja2's own render() below doesn't need the
        # same treatment: unlike str.format(), it silently renders a
        # missing variable as empty rather than raising.)
        raise ValueError(f"Missing context key {exc} for email template '{template_name}'") from exc
    html_body = _env.get_template(f"email/{spec.html_template_name}").render(**context)

    log = EmailLog(
        customer_id=customer_id, order_id=order_id, to_email=to_email, template_name=template_name,
        status=EmailStatus.QUEUED, celery_task_id=celery_task_id,
    )
    db.add(log)
    db.commit()

    try:
        client.send(to_email=to_email, subject=subject, html_body=html_body, attachments=attachments)
        log.status = EmailStatus.SENT
    except EmailSendError as exc:
        log.status = EmailStatus.FAILED
        log.error_message = str(exc)[:500]
        logger.warning("email_send_failed", extra={"template_name": template_name, "to": to_email, "error": str(exc)})
        db.commit()
        raise  # let the Celery task decide whether to retry
    db.commit()
    return log
