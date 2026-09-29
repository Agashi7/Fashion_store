"""Broadcast messaging endpoints — Reconciled Spec Module 12.3.

Owner-only, not `require_any_staff`: a broadcast reaches every opted-in
customer's WhatsApp at once and, once dispatched, can't be recalled —
closer in kind to the "financial reports and sensitive settings"
Module 13.1 reserves for the Owner (and to WP18's data-request admin
actions, gated the same way) than to day-to-day catalog/order work.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_owner
from app.core.logging import get_logger
from app.modules.audit.service import record_audit
from app.modules.marketing import service
from app.modules.marketing.schemas import BroadcastCreateIn, BroadcastOut
from app.modules.staff.models import Staff

logger = get_logger(__name__)

router = APIRouter(prefix="/marketing/broadcasts", tags=["marketing"], dependencies=[Depends(require_owner)])


@router.post("", response_model=BroadcastOut, status_code=status.HTTP_201_CREATED)
def create_broadcast(
    payload: BroadcastCreateIn, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_owner)
) -> BroadcastOut:
    broadcast = service.create_broadcast(db, payload)
    record_audit(
        db, staff=acting_staff, action="broadcast.create", entity_type="broadcast", entity_id=broadcast.id,
        after={"message_template": broadcast.message_template, "target_segment": broadcast.target_segment.value},
    )
    db.commit()
    db.refresh(broadcast)
    return BroadcastOut.model_validate(broadcast)


@router.get("", response_model=list[BroadcastOut])
def list_broadcasts(db: Session = Depends(get_db)) -> list[BroadcastOut]:
    return [BroadcastOut.model_validate(row) for row in service.list_broadcasts(db)]


@router.get("/{broadcast_id}", response_model=BroadcastOut)
def get_broadcast(broadcast_id: str, db: Session = Depends(get_db)) -> BroadcastOut:
    return BroadcastOut.model_validate(service.get_broadcast_or_404(db, broadcast_id))


@router.post("/{broadcast_id}/send", response_model=BroadcastOut)
def dispatch_broadcast(
    broadcast_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_owner)
) -> BroadcastOut:
    """Module 12.3 — the deliberate, separate "make it happen" action;
    see marketing/service.py::dispatch_broadcast for why creation alone
    never sends anything."""
    broadcast = service.dispatch_broadcast(db, broadcast_id)
    record_audit(
        db, staff=acting_staff, action="broadcast.dispatch", entity_type="broadcast", entity_id=broadcast.id,
        after={"scheduled_at": str(broadcast.scheduled_at) if broadcast.scheduled_at else None},
    )
    db.commit()
    # A pentest pass found queuing the Celery send before this commit
    # let a fast worker see the still-DRAFT row and silently no-op —
    # queuing only once the SCHEDULED status is durably committed
    # closes that race. See service.py::dispatch_broadcast's own
    # comment.
    try:
        service.queue_broadcast_send(broadcast)
    except Exception:
        # A pentest pass found a broker outage right here (Redis down, a
        # network blip) left the broadcast permanently stuck: SCHEDULED
        # (already committed above) with nothing ever queued to run it —
        # a redispatch attempt 409s forever since it's no longer DRAFT.
        # Reverting to DRAFT lets the owner simply try again once the
        # broker issue clears, with its own audit row so there's a real
        # trace of what happened rather than a broadcast that just
        # silently never sent.
        logger.exception("broadcast_queue_failed_reverting_to_draft", extra={"broadcast_id": broadcast.id})
        service.revert_broadcast_to_draft(db, broadcast.id)
        record_audit(
            db, staff=acting_staff, action="broadcast.dispatch_failed_reverted",
            entity_type="broadcast", entity_id=broadcast.id, after={"reason": "failed to queue the send"},
        )
        db.commit()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Could not queue this broadcast for sending — it has been reverted to draft. Please try again.",
        ) from None
    # Refreshed *after* queuing, not before: in test/eager-Celery mode
    # the send just ran synchronously, on its own DB session, all the
    # way to SENT/FAILED — refreshing now reflects that real current
    # state rather than the SCHEDULED snapshot from a moment ago. In
    # production (a real async worker) this still just shows SCHEDULED,
    # correctly, since the worker genuinely hasn't run yet.
    db.refresh(broadcast)
    return BroadcastOut.model_validate(broadcast)


@router.post("/{broadcast_id}/cancel", response_model=BroadcastOut)
def cancel_broadcast(
    broadcast_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_owner)
) -> BroadcastOut:
    """A pentest pass found no way to call off a SCHEDULED broadcast
    before it sends — see marketing/service.py::cancel_broadcast."""
    before_status = service.get_broadcast_or_404(db, broadcast_id).status
    broadcast = service.cancel_broadcast(db, broadcast_id)
    record_audit(
        db, staff=acting_staff, action="broadcast.cancel", entity_type="broadcast", entity_id=broadcast.id,
        before={"status": before_status.value}, after={"status": broadcast.status.value},
    )
    db.commit()
    db.refresh(broadcast)
    return BroadcastOut.model_validate(broadcast)
