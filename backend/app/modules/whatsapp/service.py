"""WhatsApp send orchestration: validates the template, calls the client,
and logs the outcome to `whatsapp_logs` — regardless of success or failure.

Ref: Master Plan WP07-T38 done-when — "API failure never blocks an order/
payment response." This module runs entirely inside the Celery task, off
the request/response path; a raised `WhatsAppSendError` here becomes a
FAILED log row and a Celery retry, never an error surfaced to whoever
queued the send.
"""
import hashlib
import hmac
import json

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.encryption import mask_account_number
from app.core.logging import get_logger
from app.core.time import utcnow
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
    broadcast_id: str | None = None,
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
        status=WhatsAppStatus.QUEUED, celery_task_id=celery_task_id, broadcast_id=broadcast_id,
    )
    db.add(log)
    db.commit()

    try:
        provider_message_id = client.send_template_message(
            to_phone=to_phone, template_name=template_name, params=params
        )
        log.status = WhatsAppStatus.SENT
        log.provider_message_id = provider_message_id
    except WhatsAppSendError as exc:
        log.status = WhatsAppStatus.FAILED
        log.error_message = str(exc)[:500]
        # A pentest pass found this logged the real, unmasked `to_phone`
        # — app logs are outside anything account deletion can redact
        # (see compliance/service.py's own "retain but scrub" DB
        # redaction, which has no equivalent reach into log output), so
        # a failed send permanently left a real phone number sitting
        # outside the database. Masked the same way settings' own bank
        # account number already is: only the last 4 digits survive.
        logger.warning(
            "whatsapp_send_failed",
            extra={"template_name": template_name, "to": mask_account_number(to_phone), "error": str(exc)},
        )
        db.commit()
        raise  # let the Celery task decide whether to retry
    db.commit()
    return log


# --- Inbound status-callback / opt-out webhook (F69) ------------------------
#
# A pentest pass found nothing consumed WHATSAPP_WEBHOOK_VERIFY_TOKEN at
# all: "SENT" only ever meant Meta's API accepted the call, never that a
# phone actually received anything, and a customer replying STOP (or
# tapping Meta's own opt-out button on a marketing template) had no
# effect on `marketing_consent` — broadcasts kept going to them, which
# also risks the WhatsApp Business number's own quality rating with Meta.

_STATUS_CALLBACK_MAP: dict[str, WhatsAppStatus] = {
    "sent": WhatsAppStatus.SENT,
    "delivered": WhatsAppStatus.DELIVERED,
    "read": WhatsAppStatus.READ,
    "failed": WhatsAppStatus.FAILED,
}
# Meta gives no ordering guarantee between callbacks for the same
# message — a "sent" callback can arrive after "delivered" already has.
# Ranked so a late, out-of-order replay can never move a log row
# backwards; FAILED is handled separately below since it's a terminal
# outcome regardless of the current status.
_STATUS_PROGRESS_RANK: dict[WhatsAppStatus, int] = {
    WhatsAppStatus.QUEUED: 0,
    WhatsAppStatus.SENT: 1,
    WhatsAppStatus.DELIVERED: 2,
    WhatsAppStatus.READ: 3,
}
_OPT_OUT_KEYWORDS = ("stop", "unsubscribe")


def verify_webhook_signature(payload_body: bytes, signature: str) -> bool:
    """Meta signs every webhook POST with `X-Hub-Signature-256: sha256=<hmac>`
    over the raw body, keyed with the app secret from Meta's own App
    Dashboard. Fails closed on an unconfigured secret — same reasoning as
    payments/gateway.py's own Razorpay webhook check: no secret means no
    delivery can ever be treated as authentic, not "trust everything.\""""
    settings = get_settings()
    if not settings.WHATSAPP_APP_SECRET or not signature.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(settings.WHATSAPP_APP_SECRET.encode(), payload_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _apply_status_callback(db: Session, status_update: dict) -> None:
    provider_message_id = status_update.get("id")
    new_status_str = status_update.get("status")
    if not provider_message_id or new_status_str not in _STATUS_CALLBACK_MAP:
        return
    log = db.execute(
        select(WhatsAppLog).where(WhatsAppLog.provider_message_id == provider_message_id)
    ).scalar_one_or_none()
    if log is None:
        return  # a callback for a send this app didn't make (or predates this column) — nothing to update
    new_status = _STATUS_CALLBACK_MAP[new_status_str]
    if new_status == WhatsAppStatus.FAILED:
        log.status = WhatsAppStatus.FAILED
        errors = status_update.get("errors") or []
        if errors:
            log.error_message = str(errors[0].get("title", "delivery failed"))[:500]
    elif _STATUS_PROGRESS_RANK.get(new_status, -1) > _STATUS_PROGRESS_RANK.get(log.status, -1):
        log.status = new_status


def _apply_inbound_message(db: Session, message: dict) -> None:
    """Flips `marketing_consent` off on a STOP-style reply or Meta's own
    opt-out quick-reply button — customer-initiated, so this logs
    structurally rather than writing an audit_log row (that table
    requires a real staff_id; no staff actor exists for a webhook
    event, the same reasoning staff/service.py's unknown-identifier
    login failure already logs rather than audits).

    Also sets `whatsapp_opted_out_at`, deliberately separate from
    `marketing_consent` — a pentest pass found a customer who explicitly
    replied STOP still got abandoned-cart reminders and wishlist restock/
    discount alerts, none of which are gated on `marketing_consent` at
    all (see Customer.whatsapp_opted_out_at's own comment on why those
    are built that way). A real STOP means "stop messaging me
    altogether," strictly broader than "stop sending me broadcasts," so
    this is set even for a customer who never had `marketing_consent`
    set in the first place.
    """
    from_phone = message.get("from")
    if not from_phone:
        return
    text_body = (message.get("text") or {}).get("body", "")
    button_payload = (message.get("button") or {}).get("payload", "")
    combined = f"{text_body} {button_payload}".strip().lower()
    if not any(keyword in combined for keyword in _OPT_OUT_KEYWORDS):
        return
    phone = f"+{from_phone.lstrip('+')}"
    customer = db.execute(select(Customer).where(Customer.phone == phone)).scalar_one_or_none()
    if customer is None or (not customer.marketing_consent and customer.whatsapp_opted_out_at is not None):
        return
    customer.marketing_consent = False
    customer.consent_updated_at = utcnow()
    customer.whatsapp_opted_out_at = utcnow()
    logger.info("whatsapp_marketing_opt_out", extra={"customer_id": customer.id})


def handle_webhook_event(db: Session, *, payload_body: bytes, signature: str) -> None:
    if not verify_webhook_signature(payload_body, signature):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid webhook signature")
    try:
        data = json.loads(payload_body)
    except (ValueError, TypeError):
        return  # signature is valid but the body isn't — nothing usable to process
    for entry in data.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            for status_update in value.get("statuses", []) or []:
                _apply_status_callback(db, status_update)
            for message in value.get("messages", []) or []:
                _apply_inbound_message(db, message)
    db.commit()
