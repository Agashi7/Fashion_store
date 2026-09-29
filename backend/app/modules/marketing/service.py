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
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.marketing.models import Broadcast, BroadcastStatus
from app.modules.marketing.schemas import BroadcastCreateIn
from app.modules.whatsapp.client import WhatsAppSender, WhatsAppSendError
from app.modules.whatsapp.models import WhatsAppLog, WhatsAppStatus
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
_ACCEPTED_STATUSES = (WhatsAppStatus.SENT, WhatsAppStatus.DELIVERED, WhatsAppStatus.READ)

# A pentest pass found a worker crash mid-campaign left a broadcast stuck
# at SENDING forever: the old claim only ever matched SCHEDULED, so the
# stalled broadcast could never be picked up again by anyone, and Celery's
# own at-least-once redelivery doesn't help here either — the broker
# transport's visibility_timeout is deliberately a full day (see
# celery_app.py's own comment, there for a completely different reason:
# not redelivering a far-future *scheduled* send too early), so a
# genuinely dead worker's task wouldn't even be redelivered for up to a
# day. `app.tasks.marketing_tasks.resume_stuck_broadcasts` (a separate
# beat task, decoupled from broker redelivery entirely) re-queues any
# broadcast whose own `updated_at` — bumped on every per-batch progress
# commit below — has gone stale for longer than this, and this module's
# own claim (see execute_broadcast_send) accepts a stale-SENDING broadcast
# the same way it accepts a SCHEDULED one.
STALE_SENDING_MINUTES = 15


# execute_broadcast_send's own per-recipient params dict only ever fills
# `customer_name` — whatsapp/templates.py's own registry comment already
# documents this as the one param a marketing-category template may
# declare (or none). A pentest pass found _validate_marketing_template
# never actually checked that: a marketing template declaring any other
# param passed draft creation fine, then failed on literally the first
# recipient (a missing-param ValueError from whatsapp/service.py::
# send_template) and marked the entire campaign FAILED.
_ALLOWED_BROADCAST_PARAM_KEYS = frozenset({"customer_name"})

# A pentest pass found scheduled_at had no upper bound at all — a
# broadcast scheduled arbitrarily far out sits SCHEDULED indefinitely,
# and (before the F69 visibility_timeout fix) risked exactly the
# redelivery-before-eta bug that fix closed. Bounding the horizon keeps a
# scheduled send comfortably inside the same window that fix already
# covers, rather than relying on staff to just never schedule further out.
MAX_SCHEDULE_AHEAD_DAYS = 7


def _validate_marketing_template(template_name: str) -> None:
    """Raises a clean HTTPException(400) either way — for an unregistered
    name, a registered-but-wrong-category one, or one declaring a param
    this broadcast path can never actually supply — so a typo'd or
    unsupported template fails at draft-creation time, not silently on
    the first real recipient."""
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
    unsupported = set(spec.param_keys) - _ALLOWED_BROADCAST_PARAM_KEYS
    if unsupported:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{template_name}' declares param(s) {sorted(unsupported)} a broadcast can't supply — "
            f"only {sorted(_ALLOWED_BROADCAST_PARAM_KEYS)} is available per recipient.",
        )


def _validate_schedule(scheduled_at) -> None:
    if scheduled_at is None:
        return
    max_scheduled_at = utcnow() + timedelta(days=MAX_SCHEDULE_AHEAD_DAYS)
    if scheduled_at > max_scheduled_at:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"A broadcast cannot be scheduled more than {MAX_SCHEDULE_AHEAD_DAYS} days ahead.",
        )


def create_broadcast(db: Session, payload: BroadcastCreateIn) -> Broadcast:
    _validate_marketing_template(payload.message_template)
    _validate_schedule(payload.scheduled_at)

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

    A pentest pass found the DRAFT->SCHEDULED transition itself was a
    check-then-set, not atomic — the exact same TOCTOU shape (and same
    fix) as execute_broadcast_send's own SCHEDULED->SENDING claim,
    already closed once for double-sending: two concurrent dispatch
    calls (a genuine admin double-click, or two browser tabs) could both
    read DRAFT and both pass the check. The UPDATE...WHERE claim below
    means only the caller whose own claim actually matches a row
    proceeds; a second, racing dispatch matches zero rows and 409s.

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
    call it only after this change's own commit is durable, and see
    marketing/router.py::dispatch_broadcast for what happens if that
    queuing call itself then fails.
    """
    broadcast = get_broadcast_or_404(db, broadcast_id)
    if broadcast.status != BroadcastStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This broadcast has already been {broadcast.status.value}")

    claim = db.execute(
        update(Broadcast)
        .where(Broadcast.id == broadcast.id, Broadcast.status == BroadcastStatus.DRAFT)
        .values(status=BroadcastStatus.SCHEDULED)
    )
    if claim.rowcount == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This broadcast has already been {broadcast.status.value}")
    db.flush()
    db.refresh(broadcast)
    return broadcast


def revert_broadcast_to_draft(db: Session, broadcast_id: str) -> None:
    """Called by the router when queue_broadcast_send's own Celery
    `.delay()`/`.apply_async()` call fails *after* dispatch_broadcast's
    SCHEDULED status and its audit row have already committed for real —
    a pentest pass found that combination left the broadcast permanently
    stuck: SCHEDULED with nothing ever queued to run it, and a redispatch
    attempt 409ing forever since it's no longer DRAFT. Rolling back to
    DRAFT in a fresh commit here (the original commit already happened
    and can't itself be undone) lets the owner simply try dispatch again
    once the broker issue clears, rather than the broadcast being
    unrecoverable without a direct DB fix. The router records its own
    separate audit row for this revert — see marketing/router.py."""
    db.execute(
        update(Broadcast)
        .where(Broadcast.id == broadcast_id, Broadcast.status == BroadcastStatus.SCHEDULED)
        .values(status=BroadcastStatus.DRAFT)
    )
    db.commit()


def cancel_broadcast(db: Session, broadcast_id: str) -> Broadcast:
    """A pentest pass found no way to call off a SCHEDULED broadcast
    before it sends — a mistaken template or a schedule set far enough
    out that the owner changes their mind had no recourse but to wait it
    out. Atomic UPDATE...WHERE claim, same shape as dispatch_broadcast's
    own DRAFT->SCHEDULED one, so a cancel racing the exact moment a
    worker's own claim moves it to SENDING can't land on a broadcast
    that's already (or about to be) sending. Does not commit — the
    caller (marketing/router.py) pairs this with its own audit_log row.
    """
    broadcast = get_broadcast_or_404(db, broadcast_id)
    if broadcast.status != BroadcastStatus.SCHEDULED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only a scheduled broadcast can be cancelled (this one is {broadcast.status.value})",
        )
    claim = db.execute(
        update(Broadcast)
        .where(Broadcast.id == broadcast.id, Broadcast.status == BroadcastStatus.SCHEDULED)
        .values(status=BroadcastStatus.CANCELLED)
    )
    if claim.rowcount == 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This broadcast started sending before the cancellation could take effect"
        )
    db.flush()
    db.refresh(broadcast)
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


def find_stale_sending_broadcast_ids(db: Session) -> list[str]:
    """Called from the `resume-stuck-broadcasts` beat task
    (app/tasks/marketing_tasks.py). Read-only — just identifies
    candidates; execute_broadcast_send's own atomic claim (see its
    comment) is what actually re-checks staleness and reserves one before
    doing anything, so a candidate this misses by a few seconds one way
    or the other is not a correctness problem, only a scheduling one."""
    stale_cutoff = utcnow() - timedelta(minutes=STALE_SENDING_MINUTES)
    return list(
        db.execute(
            select(Broadcast.id).where(or_(
                and_(Broadcast.status == BroadcastStatus.SENDING, Broadcast.updated_at < stale_cutoff),
                # Repair a process crash after the dispatch transaction committed
                # but before the broker accepted the task. The atomic claim below
                # makes concurrent queued copies harmless.
                and_(Broadcast.status == BroadcastStatus.SCHEDULED,
                     or_(Broadcast.scheduled_at.is_(None), Broadcast.scheduled_at <= utcnow())),
            ))
        ).scalars().all()
    )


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


def _count_sent_for_broadcast(db: Session, broadcast_id: str) -> int:
    """The authoritative sent-count, re-derived from real WhatsAppLog rows
    rather than an in-memory counter — a resumed run (see
    execute_broadcast_send below) starts this function fresh, so a local
    `sent = 0` would silently discard whatever an earlier, crashed
    attempt already sent instead of accumulating on top of it."""
    return db.execute(
        select(func.count())
        .select_from(WhatsAppLog)
        .where(WhatsAppLog.broadcast_id == broadcast_id, WhatsAppLog.status.in_(_ACCEPTED_STATUSES))
    ).scalar_one()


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
    # broadcast in one atomic statement instead: only the caller whose
    # UPDATE actually matched a row (rowcount == 1) proceeds.
    #
    # A later pentest pass (F70) found a worker that crashes mid-campaign
    # left the broadcast stuck at SENDING forever — the claim only ever
    # matched SCHEDULED, so nothing could ever pick it back up (see
    # STALE_SENDING_MINUTES's own comment on why Celery's own redelivery
    # doesn't help here). The claim now also accepts a SENDING broadcast
    # whose own `updated_at` has gone stale past that threshold —
    # `app.tasks.marketing_tasks.resume_stuck_broadcasts` is what actually
    # notices and re-queues one.
    stale_cutoff = utcnow() - timedelta(minutes=STALE_SENDING_MINUTES)
    claim = db.execute(
        update(Broadcast)
        .where(
            Broadcast.id == broadcast.id,
            or_(
                and_(Broadcast.status == BroadcastStatus.SCHEDULED,
                     or_(Broadcast.scheduled_at.is_(None), Broadcast.scheduled_at <= utcnow())),
                and_(Broadcast.status == BroadcastStatus.SENDING, Broadcast.updated_at < stale_cutoff),
            ),
        )
        .values(status=BroadcastStatus.SENDING)
    )
    db.commit()
    if claim.rowcount == 0:
        return  # already claimed by another worker, or not in a sendable/stale-resumable state
    db.refresh(broadcast)

    try:
        recipients = _target_customers(db, broadcast)
        broadcast.target_count = len(recipients)
        db.commit()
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
                if not customer.marketing_consent or not customer.is_active or customer.whatsapp_opted_out_at or not customer.phone_verified_at:
                    logger.info(
                        "broadcast_recipient_skipped_consent_withdrawn",
                        extra={"broadcast_id": broadcast.id, "customer_id": customer.id},
                    )
                    continue
                # F70 — this run may be resuming a broadcast a previous,
                # now-dead worker got partway through (see the stale-claim
                # comment above); without this check, every recipient that
                # earlier attempt already reached would get a second,
                # duplicate message.
                already_sent = db.execute(
                    select(WhatsAppLog.id).where(
                        WhatsAppLog.broadcast_id == broadcast.id,
                        WhatsAppLog.customer_id == customer.id,
                        WhatsAppLog.status.in_(_ACCEPTED_STATUSES),
                    )
                ).first()
                if already_sent is not None:
                    continue
                try:
                    send_template(
                        db, client, to_phone=customer.phone, template_name=broadcast.message_template,
                        params={"customer_name": customer.name or "there"}, customer_id=customer.id,
                        broadcast_id=broadcast.id,
                    )
                except WhatsAppSendError:
                    logger.warning(
                        "broadcast_recipient_send_failed",
                        extra={"broadcast_id": broadcast.id, "customer_id": customer.id},
                    )
                    continue
            broadcast.sent_count = _count_sent_for_broadcast(db, broadcast.id)
            db.commit()
            if batch_start + BATCH_SIZE < len(recipients):
                time.sleep(BATCH_DELAY_SECONDS)
        broadcast.status = BroadcastStatus.SENT
    except Exception:
        broadcast.status = BroadcastStatus.FAILED
        db.commit()
        raise
    db.commit()
