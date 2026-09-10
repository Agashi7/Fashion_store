"""WhatsApp send orchestration: validates the template, calls the client,
and logs the outcome to `whatsapp_logs` — regardless of success or failure.

Ref: Master Plan WP07-T38 done-when — "API failure never blocks an order/
payment response." This module runs entirely inside the Celery task, off
the request/response path; a raised `WhatsAppSendError` here becomes a
FAILED log row and a Celery retry, never an error surfaced to whoever
queued the send.
"""
from sqlalchemy.orm import Session

from app.core.logging import get_logger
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
) -> WhatsAppLog:
    spec = get_template_spec(template_name)  # raises ValueError for an unregistered name — a caller bug, not a send failure
    missing = [key for key in spec.param_keys if key not in params]
    if missing:
        raise ValueError(f"Missing required param(s) for template '{template_name}': {missing}")

    log = WhatsAppLog(
        customer_id=customer_id, order_id=order_id, phone=to_phone, template_name=template_name,
        status=WhatsAppStatus.QUEUED,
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
