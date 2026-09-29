"""Celery task for broadcast sends — Master Plan WP20.

Ref: Module 12.3. Dispatched via `.delay()` (immediate) or
`.apply_async(eta=...)` (a one-time future send) from
marketing/service.py::dispatch_broadcast — never Celery Beat, which is
for recurring schedules (WP21's abandoned-cart reminder), not a single
send at a single point in time.
"""
from app.core.logging import get_logger
from app.db import session as db_session_module
from app.modules.marketing import service as marketing_service
from app.modules.marketing.service import execute_broadcast_send
from app.modules.whatsapp import client as whatsapp_client
from app.tasks.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.marketing_tasks.send_broadcast")
def send_broadcast(*, broadcast_id: str) -> None:
    """No retry wrapper: a single recipient's failure is caught and
    logged inside execute_broadcast_send itself (never aborts the rest
    of the batch), and there is no sensible way to "retry" a partially-
    sent broadcast without risking duplicate sends to whichever
    recipients already went through.
    """
    # `whatsapp_client` looked up as a module attribute rather than
    # imported by name — see notification_tasks.py's own comment on why
    # (a test's monkeypatch of `whatsapp_client.get_whatsapp_client`
    # needs this to take effect).
    db = db_session_module.SessionLocal()
    try:
        execute_broadcast_send(db, broadcast_id, client=whatsapp_client.get_whatsapp_client())
    except Exception:
        logger.exception("broadcast_send_failed", extra={"broadcast_id": broadcast_id})
        raise
    finally:
        db.close()


@celery_app.task(name="app.tasks.marketing_tasks.resume_stuck_broadcasts")
def resume_stuck_broadcasts() -> None:
    """Celery beat task (F70) — a worker crash mid-campaign otherwise left
    a broadcast stuck at SENDING forever, with nothing ever picking it
    back up (see BroadcastStatus.SENDING's own staleness-recovery comment
    in marketing/models.py, and STALE_SENDING_MINUTES in
    marketing/service.py for why Celery's own broker redelivery doesn't
    help here). Deliberately decoupled from that redelivery entirely:
    this just re-queues a fresh `send_broadcast` for anything stale, and
    that task's own execute_broadcast_send re-derives who's already been
    sent to before sending another message to anyone.
    """
    db = db_session_module.SessionLocal()
    try:
        stale_ids = marketing_service.find_stale_sending_broadcast_ids(db)
        for broadcast_id in stale_ids:
            logger.info("resuming_stale_broadcast", extra={"broadcast_id": broadcast_id})
            send_broadcast.delay(broadcast_id=broadcast_id)
    finally:
        db.close()
