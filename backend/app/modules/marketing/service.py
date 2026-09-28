"""Broadcast Messaging — Reconciled Spec Module 12.3.

Ref: Master Plan WP20. Two-step by design: creating a broadcast
(`create_broadcast`) never sends anything — it's a DRAFT until
`dispatch_broadcast` is called as a deliberate, separate action. A
single POST that both creates *and* immediately messages every
opted-in customer would make a typo one keystroke away from a real
send to the whole customer list; splitting "draft it" from "send it"
is a real safety property, not just an API-shape preference.
"""
import time

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.marketing.models import Broadcast, BroadcastStatus
from app.modules.marketing.schemas import BroadcastCreateIn
from app.modules.whatsapp.client import WhatsAppSender, WhatsAppSendError
from app.modules.whatsapp.service import send_template
from app.modules.whatsapp.templates import get_template_spec

logger = get_logger(__name__)

# A plain sequential loop with a fixed pause between batches, not a
# token-bucket/sliding-window limiter — adequate for a single store's
# WhatsApp Business Platform send-rate tier, not a high-volume sender.
# "Rate-limit-aware batch sending" (spec's own phrase) doesn't specify a
# scheme, and building a real distributed rate limiter for one store's
# opted-in list would be solving a problem this scale doesn't have.
BATCH_SIZE = 50
BATCH_DELAY_SECONDS = 2


def _validate_marketing_template(template_name: str) -> None:
    """Raises a clean HTTPException(400) either way — for an unregistered
    name or a registered-but-wrong-category one — so a typo'd template
    fails at draft-creation time, not silently at send time."""
    try:
        spec = get_template_spec(template_name)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if spec.category != "marketing":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{template_name}' is registered as a '{spec.category}' template, not 'marketing' — "
            "only a marketing-category template may be used for a broadcast.",
        )


def create_broadcast(db: Session, payload: BroadcastCreateIn) -> Broadcast:
    _validate_marketing_template(payload.message_template)

    broadcast = Broadcast(
        message_template=payload.message_template, target_segment=payload.target_segment,
        scheduled_at=payload.scheduled_at,
    )
    db.add(broadcast)
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(broadcast)
    return broadcast


def list_broadcasts(db: Session) -> list[Broadcast]:
    return list(db.execute(select(Broadcast).order_by(Broadcast.created_at.desc())).scalars().all())


def get_broadcast_or_404(db: Session, broadcast_id: str) -> Broadcast:
    broadcast = db.get(Broadcast, broadcast_id)
    if broadcast is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Broadcast not found")
    return broadcast


def dispatch_broadcast(db: Session, broadcast_id: str) -> Broadcast:
    """Moves a DRAFT to SCHEDULED. Does not commit — the caller
    (marketing/router.py) pairs this with its own audit_log row
    (RBAC-3 pattern).

    Deliberately does NOT also queue the Celery send, unlike most of
    this codebase's "flip a status, then hand off to Celery" functions:
    a pentest pass found queuing here, before this status change is
    actually committed, let a fast worker pick up the job and see the
    row still DRAFT (this function's own `flush()` is only visible
    inside this same not-yet-committed transaction, never to the
    worker's own connection) — `execute_broadcast_send` treats
    "not SCHEDULED" as an already-handled no-op and returns immediately,
    so the send silently never happens. The broadcast then commits to
    SCHEDULED for real moments later, but with nothing left to run it —
    stuck there permanently, since a redispatch attempt 409s (it's no
    longer DRAFT). See `queue_broadcast_send` below: the caller must
    call it only after this change's own commit is durable.
    """
    broadcast = get_broadcast_or_404(db, broadcast_id)
    if broadcast.status != BroadcastStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This broadcast has already been {broadcast.status.value}")

    broadcast.status = BroadcastStatus.SCHEDULED
    db.flush()
    return broadcast


def queue_broadcast_send(broadcast: Broadcast) -> None:
    """Hands the broadcast off to Celery — either `.delay()` for an
    immediate send (scheduled_at unset or already past) or
    `.apply_async(eta=...)` for a one-time future send. Deliberately
    not Celery Beat: Beat is for *recurring* schedules (WP21's
    abandoned-cart reminder), this is a single send at a single point
    in time, which `eta` is built for directly.

    Call only after `dispatch_broadcast`'s own SCHEDULED status change
    has actually committed — see that function's own comment on why.
    """
    # Deferred: app/tasks/marketing_tasks.py imports execute_broadcast_send
    # from this same module at its top level, so importing send_broadcast
    # back at this module's top level would be a circular import.
    from app.tasks.marketing_tasks import send_broadcast

    if broadcast.scheduled_at and broadcast.scheduled_at > utcnow():
        send_broadcast.apply_async(kwargs={"broadcast_id": broadcast.id}, eta=broadcast.scheduled_at)
    else:
        send_broadcast.delay(broadcast_id=broadcast.id)


def _target_customers(db: Session, broadcast: Broadcast) -> list[Customer]:
    # ALL_OPTED_IN is the only segment v1 implements (see models.py) —
    # this is where a future segment would add further filtering.
    #
    # `phone_verified_at.isnot(None)` — a pentest pass found this
    # missing: `POST /customers/me/marketing-consent` lets *any*
    # authenticated customer opt in, including one registered by
    # email/password against a phone they never proved they own (no
    # OTP step on that path — see Customer.phone_verified_at's own
    # comment). Without this gate, a broadcast would text a stranger's
    # real WhatsApp number. Same check wishlist/service.py's own
    # restock/price-drop alerts and this module's abandoned-cart
    # reminder already apply for the identical reason.
    stmt = select(Customer).where(
        Customer.marketing_consent.is_(True), Customer.is_active.is_(True), Customer.phone_verified_at.isnot(None)
    )
    return list(db.execute(stmt).scalars().all())


def execute_broadcast_send(db: Session, broadcast_id: str, *, client: WhatsAppSender) -> None:
    """Runs inside the Celery task (app/tasks/marketing_tasks.py). A
    single recipient's send failure is logged (whatsapp_logs already
    records it as FAILED via `send_template`) and skipped — it must
    never abort the rest of the campaign. Only an unexpected error
    outside the per-recipient loop marks the whole broadcast FAILED.
    """
    broadcast = get_broadcast_or_404(db, broadcast_id)
    # A pentest pass found this was a check-then-set with nothing making
    # the SCHEDULED -> SENDING transition atomic: Celery's own
    # at-least-once delivery guarantee (task_acks_late=True, see
    # celery_app.py) can redeliver this exact task to a second worker —
    # a worker crash or a slow batch outliving the broker's visibility
    # timeout both do it — and the old `if status != SCHEDULED: return`
    # read happened separately from the `status = SENDING` write, so two
    # workers could both read SCHEDULED and both send the entire
    # campaign to every recipient. The UPDATE...WHERE below claims the
    # broadcast in one atomic statement instead: only the worker whose
    # UPDATE actually matched a row (rowcount == 1) proceeds: a second,
    # redelivered execution finds status already SENDING/SENT/FAILED,
    # matches zero rows, and returns as a no-op.
    claim = db.execute(
        update(Broadcast)
        .where(Broadcast.id == broadcast.id, Broadcast.status == BroadcastStatus.SCHEDULED)
        .values(status=BroadcastStatus.SENDING)
    )
    db.commit()
    if claim.rowcount == 0:
        return  # already claimed by another worker, or not in a sendable state
    db.refresh(broadcast)

    try:
        recipients = _target_customers(db, broadcast)
        broadcast.target_count = len(recipients)
        db.commit()
        sent = 0
        for batch_start in range(0, len(recipients), BATCH_SIZE):
            batch = recipients[batch_start : batch_start + BATCH_SIZE]
            for customer in batch:
                # A pentest pass found a recipient who withdrew consent
                # *after* being selected into `recipients` above but
                # before their own turn in this loop still received the
                # message — this loop can span many batches and
                # BATCH_DELAY_SECONDS pauses for a large campaign, and
                # even within one batch, several synchronous sends'
                # worth of real time passes before a given recipient's
                # turn. `db.refresh()` forces a real read regardless of
                # this session's own expiration state, rather than
                # leaning on SQLAlchemy's incidental expire-on-commit
                # behavior between batches as an implicit, unaudited
                # consent check.
                db.refresh(customer)
                if not customer.marketing_consent or not customer.is_active:
                    logger.info(
                        "broadcast_recipient_skipped_consent_withdrawn",
                        extra={"broadcast_id": broadcast.id, "customer_id": customer.id},
                    )
                    continue
                try:
                    send_template(
                        db, client, to_phone=customer.phone, template_name=broadcast.message_template,
                        params={"customer_name": customer.name or "there"}, customer_id=customer.id,
                    )
                    sent += 1
                except WhatsAppSendError:
                    logger.warning(
                        "broadcast_recipient_send_failed",
                        extra={"broadcast_id": broadcast.id, "customer_id": customer.id},
                    )
                    continue
            broadcast.sent_count = sent
            db.commit()
            if batch_start + BATCH_SIZE < len(recipients):
                time.sleep(BATCH_DELAY_SECONDS)
        broadcast.status = BroadcastStatus.SENT
    except Exception:
        broadcast.status = BroadcastStatus.FAILED
        db.commit()
        raise
    db.commit()
