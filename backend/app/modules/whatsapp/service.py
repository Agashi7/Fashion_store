"""WhatsApp send orchestration: validates the template, calls the client,
and logs the outcome to `whatsapp_logs` — regardless of success or failure.

Ref: Master Plan WP07-T38 done-when — "API failure never blocks an order/
payment response." This module runs entirely inside the Celery task, off
the request/response path; a raised `WhatsAppSendError` here becomes a
FAILED log row and a Celery retry, never an error surfaced to whoever
queued the send.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.modules.customers.models import Customer
from app.modules.whatsapp.client import WhatsAppSender, WhatsAppSendError
from app.modules.whatsapp.models import WhatsAppLog, WhatsAppStatus
from app.modules.whatsapp.templates import get_template_spec

logger = get_logger(__name__)


def send_template(
    db: Session,
    client: WhatsAppSender,
    *,
    to_phone: str,
    template_name: str,
    params: dict[str, str],
    customer_id: str | None = None,
    order_id: str | None = None,
    celery_task_id: str | None = None,
) -> WhatsAppLog | None:
    spec = get_template_spec(template_name)  # raises ValueError for an unregistered name — a caller bug, not a send failure
    missing = [key for key in spec.param_keys if key not in params]
    if missing:
        raise ValueError(f"Missing required param(s) for template '{template_name}': {missing}")

    if celery_task_id is not None:
        # A pentest pass found Celery's own at-least-once delivery
        # guarantee had nothing here to catch a redelivered task —
        # executing the same task id twice sent the same message
        # twice, dispatch had no dedup check at all. Only a row that
        # actually reached SENT counts as "already done": a QUEUED row
        # from a prior attempt that never got this far (crashed before
        # calling the client) genuinely never sent anything, so this
        # redelivery correctly proceeds to send for real.
        already_sent = db.execute(
            select(WhatsAppLog).where(
                WhatsAppLog.celery_task_id == celery_task_id, WhatsAppLog.status == WhatsAppStatus.SENT
            )
        ).scalar_one_or_none()
        if already_sent is not None:
            logger.info("whatsapp_send_skipped_duplicate_task", extra={"celery_task_id": celery_task_id})
            return already_sent

    if customer_id is not None:
        # A pentest pass found a queued send still went out using the
        # phone number baked into the task's own arguments even after
        # the account had since been anonymised/deactivated (DPDP
        # deletion, Module 5.4) between queue time and this worker
        # actually running it — nothing here re-checked account status
        # at send time. Re-derives the destination from the customer's
        # *current* row rather than trusting the caller's own
        # `to_phone`: an active customer's possibly-since-changed phone
        # is what actually gets used, and an inactive/deleted account
        # gets no send at all, regardless of what was queued.
        customer = db.get(Customer, customer_id)
        if customer is None or not customer.is_active:
            logger.info(
                "whatsapp_send_skipped_inactive_customer",
                extra={"customer_id": customer_id, "template_name": template_name},
            )
            return None
        to_phone = customer.phone

    log = WhatsAppLog(
        customer_id=customer_id, order_id=order_id, phone=to_phone, template_name=template_name,
        status=WhatsAppStatus.QUEUED, celery_task_id=celery_task_id,
    )
    db.add(log)
    db.commit()

    try:
        client.send_template_message(to_phone=to_phone, template_name=template_name, params=params)
        log.status = WhatsAppStatus.SENT
    except WhatsAppSendError as exc:
        log.status = WhatsAppStatus.FAILED
        log.error_message = str(exc)[:500]
        logger.warning("whatsapp_send_failed", extra={"template_name": template_name, "to": to_phone, "error": str(exc)})
        db.commit()
        raise  # let the Celery task decide whether to retry
    db.commit()
    return log
