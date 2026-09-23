"""Broadcast messaging — Master Plan WP20: broadcasts table + admin
workflow (Module 12.3).
"""
import pytest
from fastapi import HTTPException

from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.marketing import service as marketing_service
from app.modules.marketing.models import BroadcastStatus
from app.modules.marketing.schemas import BroadcastCreateIn
from app.modules.whatsapp.client import WhatsAppSender, WhatsAppSendError


def _make_customer(
    db_session, phone="+919666800001", opted_in=True, is_active=True, name=None, phone_verified=True
) -> Customer:
    customer = Customer(
        phone=phone, name=name, is_guest=False, is_verified=True,
        marketing_consent=opted_in, is_active=is_active,
        phone_verified_at=utcnow() if phone_verified else None,
    )
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def test_create_broadcast_requires_registered_template(db_session):
    with pytest.raises(HTTPException) as exc_info:
        marketing_service.create_broadcast(db_session, BroadcastCreateIn(message_template="not_a_real_template"))
    assert exc_info.value.status_code == 400


def test_create_broadcast_rejects_non_marketing_category_template(db_session):
    with pytest.raises(HTTPException) as exc_info:
        marketing_service.create_broadcast(db_session, BroadcastCreateIn(message_template="order_confirmed"))
    assert exc_info.value.status_code == 400
    assert "marketing" in exc_info.value.detail.lower()


def test_create_broadcast_succeeds_as_draft(db_session):
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    assert broadcast.status == BroadcastStatus.DRAFT
    assert broadcast.sent_count == 0
    assert broadcast.target_count is None  # not yet known — never a fabricated 0


def test_list_broadcasts_newest_first(db_session):
    b1 = marketing_service.create_broadcast(db_session, BroadcastCreateIn(message_template="festival_sale_announcement"))
    b2 = marketing_service.create_broadcast(db_session, BroadcastCreateIn(message_template="festival_sale_announcement"))
    ids = [b.id for b in marketing_service.list_broadcasts(db_session)]
    assert ids[:2] == [b2.id, b1.id]


def test_dispatch_broadcast_sends_only_to_opted_in_active_customers(db_session, fake_whatsapp):
    opted_in = _make_customer(db_session, phone="+919666800002", opted_in=True, name="Meena")
    _make_customer(db_session, phone="+919666800003", opted_in=False)  # not opted in
    _make_customer(db_session, phone="+919666800004", opted_in=True, is_active=False)  # opted in but inactive
    # N5 pentest fix: opted in and active, but the phone was never
    # OTP-verified (e.g. registered by email/password) — must not
    # receive a broadcast either.
    _make_customer(db_session, phone="+919666800011", opted_in=True, phone_verified=False)

    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    marketing_service.dispatch_broadcast(db_session, broadcast.id)
    db_session.commit()
    db_session.refresh(broadcast)
    # N6 pentest fix: dispatch_broadcast no longer queues the Celery
    # send itself (see its own comment) — the caller queues only after
    # this commit, same as marketing/router.py does.
    marketing_service.queue_broadcast_send(broadcast)
    db_session.refresh(broadcast)

    assert broadcast.status == BroadcastStatus.SENT
    assert broadcast.sent_count == 1
    assert broadcast.target_count == 1  # the one real opted-in, verified, active customer — not the other three
    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["to_phone"] == opted_in.phone
    assert fake_whatsapp.sent[0]["params"]["customer_name"] == "Meena"


def test_dispatch_already_dispatched_broadcast_conflicts(db_session, fake_whatsapp):
    _make_customer(db_session, phone="+919666800005")
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    marketing_service.dispatch_broadcast(db_session, broadcast.id)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        marketing_service.dispatch_broadcast(db_session, broadcast.id)
    assert exc_info.value.status_code == 409


def test_dispatch_future_scheduled_broadcast_uses_eta(db_session, monkeypatch):
    from datetime import timedelta

    from app.core.time import utcnow

    future = utcnow() + timedelta(days=1)
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement", scheduled_at=future)
    )

    calls = {}

    def fake_apply_async(kwargs, eta):
        calls["kwargs"] = kwargs
        calls["eta"] = eta

    def fake_delay(**kwargs):
        calls["delay_called"] = True

    from app.tasks import marketing_tasks

    monkeypatch.setattr(marketing_tasks.send_broadcast, "apply_async", fake_apply_async)
    monkeypatch.setattr(marketing_tasks.send_broadcast, "delay", fake_delay)

    updated = marketing_service.dispatch_broadcast(db_session, broadcast.id)
    db_session.commit()
    # N6 pentest fix: queuing is now a separate step, called only after
    # the SCHEDULED status above is durably committed — see
    # marketing/service.py::dispatch_broadcast's own comment and
    # marketing/router.py's real call site.
    marketing_service.queue_broadcast_send(updated)

    assert updated.status == BroadcastStatus.SCHEDULED
    assert calls["kwargs"] == {"broadcast_id": broadcast.id}
    assert calls["eta"] == future
    assert "delay_called" not in calls


def test_one_recipient_failure_does_not_abort_the_rest(db_session):
    good = _make_customer(db_session, phone="+919666800006", opted_in=True)
    bad = _make_customer(db_session, phone="+919666800007", opted_in=True)

    class _PartiallyFailingSender(WhatsAppSender):
        def send_template_message(self, *, to_phone, template_name, params):
            if to_phone == bad.phone:
                raise WhatsAppSendError("simulated failure for this recipient")
            return "wamid.fake"

    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    # execute_broadcast_send only acts on a SCHEDULED broadcast (its
    # duplicate-trigger guard treats anything else as a no-op) — move it
    # there directly rather than going through dispatch_broadcast, which
    # would hand off to Celery instead of letting this test drive the send.
    broadcast.status = BroadcastStatus.SCHEDULED
    db_session.commit()
    marketing_service.execute_broadcast_send(db_session, broadcast.id, client=_PartiallyFailingSender())
    db_session.commit()
    db_session.refresh(broadcast)

    assert broadcast.status == BroadcastStatus.SENT  # the batch as a whole still completes
    assert broadcast.sent_count == 1  # only the successful recipient counted
    assert good.phone != bad.phone


def test_unexpected_error_marks_broadcast_failed(db_session, fake_whatsapp, monkeypatch):
    _make_customer(db_session, phone="+919666800008")
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )

    def _boom(db, broadcast):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(marketing_service, "_target_customers", _boom)

    broadcast.status = BroadcastStatus.SCHEDULED
    db_session.commit()
    with pytest.raises(RuntimeError):
        marketing_service.execute_broadcast_send(db_session, broadcast.id, client=fake_whatsapp)
    db_session.commit()
    db_session.refresh(broadcast)
    assert broadcast.status == BroadcastStatus.FAILED


def test_batches_pause_between_chunks(db_session, fake_whatsapp, monkeypatch):
    monkeypatch.setattr(marketing_service, "BATCH_SIZE", 1)
    sleep_calls = []
    monkeypatch.setattr(marketing_service.time, "sleep", lambda seconds: sleep_calls.append(seconds))

    _make_customer(db_session, phone="+919666800009")
    _make_customer(db_session, phone="+919666800010")
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    broadcast.status = BroadcastStatus.SCHEDULED
    db_session.commit()
    marketing_service.execute_broadcast_send(db_session, broadcast.id, client=fake_whatsapp)
    db_session.commit()

    assert len(sleep_calls) == 1  # one pause between the two 1-customer batches, none after the last


# --- N6 pentest fix: queuing must happen only after the SCHEDULED status ---
# --- change is durably committed, not as a side effect of dispatch_broadcast


def test_dispatch_broadcast_alone_does_not_queue_anything(db_session, monkeypatch):
    """A pentest pass found the Celery send was queued *before* the
    SCHEDULED status change committed — a fast worker could see the row
    still DRAFT (this function's own flush isn't visible outside this
    transaction) and exit as a same-status no-op, permanently stranding
    the broadcast at SCHEDULED with nothing left to actually send it
    (a redispatch attempt 409s: it's no longer DRAFT). Fixed by
    splitting queuing into its own explicit step
    (queue_broadcast_send), which the caller must call only after its
    own commit — confirmed here: dispatch_broadcast by itself must
    never touch Celery at all."""
    _make_customer(db_session, phone="+919666800012", opted_in=True)
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )

    from app.tasks import marketing_tasks

    calls = []
    monkeypatch.setattr(marketing_tasks.send_broadcast, "delay", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(marketing_tasks.send_broadcast, "apply_async", lambda **kwargs: calls.append(kwargs))

    updated = marketing_service.dispatch_broadcast(db_session, broadcast.id)
    db_session.commit()

    assert updated.status == BroadcastStatus.SCHEDULED
    assert calls == []  # nothing queued yet — that's the caller's own, separate, later step


def test_a_worker_racing_ahead_of_commit_is_a_safe_no_op(db_session):
    """Simulates the exact race the bug report describes: a worker
    picks up the send before the SCHEDULED status change is visible to
    it. Directly calling execute_broadcast_send on a still-DRAFT
    broadcast (what a too-fast worker would see) must be a harmless
    no-op, not a silent "handled" that leaves nothing to actually send
    it later."""
    _make_customer(db_session, phone="+919666800013", opted_in=True)
    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    assert broadcast.status == BroadcastStatus.DRAFT

    from app.modules.whatsapp.client import WhatsAppSender

    class _NoOpSender(WhatsAppSender):
        def send_template_message(self, *, to_phone, template_name, params):
            raise AssertionError("must never be called for a still-DRAFT broadcast")

    marketing_service.execute_broadcast_send(db_session, broadcast.id, client=_NoOpSender())
    db_session.refresh(broadcast)
    assert broadcast.status == BroadcastStatus.DRAFT  # untouched — a real dispatch can still queue it properly later


# --- N7 pentest fix: consent withdrawn mid-delivery must be honoured -------


def test_recipient_who_withdraws_consent_mid_batch_is_skipped(db_session, fake_whatsapp, monkeypatch):
    """A pentest pass found a recipient who withdrew consent *after*
    being selected into the target list but before their own turn in
    the send loop still received the message — nothing re-checked
    consent at actual send time."""
    monkeypatch.setattr(marketing_service, "BATCH_SIZE", 1)
    monkeypatch.setattr(marketing_service.time, "sleep", lambda seconds: None)

    stays_opted_in = _make_customer(db_session, phone="+919666800014", opted_in=True, name="Stays")
    withdraws = _make_customer(db_session, phone="+919666800015", opted_in=True, name="Withdraws")

    broadcast = marketing_service.create_broadcast(
        db_session, BroadcastCreateIn(message_template="festival_sale_announcement")
    )
    broadcast.status = BroadcastStatus.SCHEDULED
    db_session.commit()

    real_send_template = marketing_service.send_template

    def withdraw_consent_after_first_send(db, client, **kwargs):
        result = real_send_template(db, client, **kwargs)
        if kwargs.get("customer_id") == stays_opted_in.id:
            # Simulates the shopper withdrawing consent right after the
            # first recipient's send but before the second recipient's
            # own turn — the exact window this loop's own pause between
            # single-recipient batches leaves open.
            withdraws.marketing_consent = False
            db.commit()
        return result

    monkeypatch.setattr(marketing_service, "send_template", withdraw_consent_after_first_send)

    marketing_service.execute_broadcast_send(db_session, broadcast.id, client=fake_whatsapp)
    db_session.commit()
    db_session.refresh(broadcast)

    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["params"]["customer_name"] == "Stays"
    assert broadcast.sent_count == 1
    assert broadcast.target_count == 2  # both were genuinely selected — one was correctly skipped at send time
