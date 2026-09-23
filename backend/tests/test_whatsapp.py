"""WhatsApp notifications — Master Plan WP07-T37/T38 done-when checks."""
import httpx
import pytest
from sqlalchemy import select

from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.whatsapp import service as whatsapp_service
from app.modules.whatsapp.client import MetaWhatsAppClient, WhatsAppSendError
from app.modules.whatsapp.models import WhatsAppLog, WhatsAppStatus
from app.modules.whatsapp.templates import TEMPLATE_REGISTRY, get_template_spec


def _make_customer(db_session, phone="+919000090001", is_active=True) -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True, is_active=is_active, phone_verified_at=utcnow())
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def test_registry_has_the_four_order_lifecycle_templates_plus_low_stock_and_otp():
    for name in ["order_confirmed", "order_shipped", "order_delivered", "order_cancelled", "low_stock_alert", "otp_code"]:
        assert name in TEMPLATE_REGISTRY


def test_unregistered_template_raises():
    with pytest.raises(ValueError):
        get_template_spec("not_a_real_template")


def test_send_template_success_logs_sent(db_session, fake_whatsapp):
    log = whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone="+919000000001", template_name="order_confirmed",
        params={"order_id": "order-123"},
    )
    assert log.status == WhatsAppStatus.SENT
    assert fake_whatsapp.sent[0]["to_phone"] == "+919000000001"
    assert fake_whatsapp.sent[0]["params"] == {"order_id": "order-123"}

    row = db_session.execute(select(WhatsAppLog).where(WhatsAppLog.id == log.id)).scalar_one()
    assert row.status == WhatsAppStatus.SENT


def test_send_failure_is_logged_and_reraised_for_the_celery_task_to_retry(db_session, fake_whatsapp):
    """`send_template` itself deliberately still raises on failure — that's
    what lets the Celery task (app/tasks/notification_tasks.py) decide to
    retry. T38's actual "never blocks a request/response" guarantee is
    structural: every call site fires this via `.delay()` and returns
    immediately, never awaiting the outcome — see test_orders_router.py's
    end-to-end flows, which complete successfully regardless of what this
    function does."""
    fake_whatsapp.should_fail = True
    with pytest.raises(WhatsAppSendError):
        whatsapp_service.send_template(
            db_session, fake_whatsapp, to_phone="+919000000002", template_name="order_confirmed",
            params={"order_id": "order-1"},
        )
    row = db_session.execute(
        select(WhatsAppLog).where(WhatsAppLog.phone == "+919000000002")
    ).scalar_one()
    assert row.status == WhatsAppStatus.FAILED
    assert row.error_message


def test_missing_required_param_raises_value_error(db_session, fake_whatsapp):
    with pytest.raises(ValueError):
        whatsapp_service.send_template(
            db_session, fake_whatsapp, to_phone="+919000000003", template_name="order_shipped",
            params={"order_id": "order-1"},  # missing tracking_number
        )


def test_celery_task_retries_on_transient_send_failure(db_session, fake_whatsapp, monkeypatch):
    """The task (not the lower-level service function) is what call sites
    actually invoke — confirms it reacts to a failed send by retrying
    rather than either swallowing it silently or crashing outright."""
    from app.db import session as db_session_module
    from app.tasks.notification_tasks import send_whatsapp_template

    fake_whatsapp.should_fail = True
    monkeypatch.setattr(db_session_module, "SessionLocal", lambda: db_session)

    retry_calls = []
    monkeypatch.setattr(
        send_whatsapp_template, "retry", lambda *a, exc=None, **k: retry_calls.append(exc) or Exception("stop-retry-loop")
    )

    with pytest.raises(Exception, match="stop-retry-loop"):
        send_whatsapp_template.apply(
            kwargs={"to": "+919000000004", "template_name": "order_confirmed", "params": {"order_id": "order-1"}}
        ).get()

    assert len(retry_calls) == 1
    assert isinstance(retry_calls[0], WhatsAppSendError)


# --- N2 pentest fix: a network-level failure must be caught, not escape ----
# --- raw past the retry handler ---------------------------------------------


def test_network_failure_is_wrapped_as_whatsapp_send_error(monkeypatch):
    """A pentest pass found a simulated connection timeout escaped
    `send_template_message` entirely — `httpx.post` only had its
    response's status code checked, no try/except around the call
    itself, so a raw `httpx.ConnectTimeout` (or any other network-level
    failure) propagated straight out. That's past
    whatsapp/service.py::send_template's own `except WhatsAppSendError`
    and past the Celery task's identical handler, so `self.retry()`
    never ran — the message stayed logged as QUEUED with zero retries,
    exactly as reported."""

    def _raise_timeout(*args, **kwargs):
        raise httpx.ConnectTimeout("simulated connection timeout")

    monkeypatch.setattr(httpx, "post", _raise_timeout)

    client = MetaWhatsAppClient(phone_number_id="123", access_token="token")
    with pytest.raises(WhatsAppSendError):
        client.send_template_message(
            to_phone="+919000000005", template_name="order_confirmed", params={"order_id": "order-1"}
        )


def test_network_failure_reaches_the_normal_failed_and_retry_path(db_session, monkeypatch):
    """End-to-end through send_template (not the fake sender, which
    can't reproduce a network-level failure) — confirms the wrapped
    error actually lands as a FAILED log row with a real error message,
    the same outcome a >=400 response already got, not a silently
    abandoned QUEUED row."""

    def _raise_timeout(*args, **kwargs):
        raise httpx.ConnectTimeout("simulated connection timeout")

    monkeypatch.setattr(httpx, "post", _raise_timeout)
    client = MetaWhatsAppClient(phone_number_id="123", access_token="token")

    with pytest.raises(WhatsAppSendError):
        whatsapp_service.send_template(
            db_session, client, to_phone="+919000000006", template_name="order_confirmed",
            params={"order_id": "order-1"},
        )
    row = db_session.execute(select(WhatsAppLog).where(WhatsAppLog.phone == "+919000000006")).scalar_one()
    assert row.status == WhatsAppStatus.FAILED  # not QUEUED
    assert "simulated connection timeout" in row.error_message


# --- N4 pentest fix: a redelivered Celery task must not send twice ---------


def test_same_celery_task_id_does_not_send_twice(db_session, fake_whatsapp):
    """A pentest pass found dispatch had no dedup check at all —
    executing the same Celery task id twice (Celery's own at-least-once
    delivery guarantee redelivering after a worker crashes post-send,
    pre-ack) sent two messages."""
    first = whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone="+919000000007", template_name="order_confirmed",
        params={"order_id": "order-1"}, celery_task_id="task-abc-123",
    )
    assert first.status == WhatsAppStatus.SENT
    assert len(fake_whatsapp.sent) == 1

    second = whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone="+919000000007", template_name="order_confirmed",
        params={"order_id": "order-1"}, celery_task_id="task-abc-123",
    )
    assert second.id == first.id  # the same, already-sent row — not a new send
    assert len(fake_whatsapp.sent) == 1  # still just the one real send


def test_different_celery_task_ids_both_send(db_session, fake_whatsapp):
    """Dedup is scoped to one specific task id — two genuinely different
    tasks (e.g. two separate order-status notifications) must not be
    conflated."""
    whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone="+919000000008", template_name="order_confirmed",
        params={"order_id": "order-1"}, celery_task_id="task-one",
    )
    whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone="+919000000008", template_name="order_shipped",
        params={"order_id": "order-1", "tracking_number": "AWB1"}, celery_task_id="task-two",
    )
    assert len(fake_whatsapp.sent) == 2


def test_a_queued_but_never_sent_task_id_is_retried_not_skipped(db_session, fake_whatsapp):
    """A prior attempt that logged QUEUED but crashed before ever
    calling the client genuinely never sent anything — a redelivery of
    that same task id must still go through, not be treated as a
    duplicate."""
    stuck = WhatsAppLog(
        phone="+919000000009", template_name="order_confirmed", status=WhatsAppStatus.QUEUED,
        celery_task_id="task-stuck",
    )
    db_session.add(stuck)
    db_session.commit()

    result = whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone="+919000000009", template_name="order_confirmed",
        params={"order_id": "order-1"}, celery_task_id="task-stuck",
    )
    assert result.status == WhatsAppStatus.SENT
    assert len(fake_whatsapp.sent) == 1


# --- N8 pentest fix: a queued send must re-check account status --------------


def test_send_is_skipped_for_an_inactive_customer(db_session, fake_whatsapp):
    """A pentest pass found a queued cart reminder used the original
    phone number after successful anonymization — the worker never
    rechecked account status at send time, only whatever was baked into
    the task's own arguments at queue time."""
    customer = _make_customer(db_session, phone="+919000000010", is_active=False)

    result = whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone=customer.phone, template_name="order_confirmed",
        params={"order_id": "order-1"}, customer_id=customer.id,
    )
    assert result is None
    assert fake_whatsapp.sent == []
    assert db_session.query(WhatsAppLog).filter_by(customer_id=customer.id).count() == 0


def test_send_uses_the_customers_current_phone_not_the_queued_one(db_session, fake_whatsapp):
    """Re-derives the destination from the customer row at send time —
    an account's phone can legitimately change between queue time and
    delivery; the stale, queue-time value must never win over the
    current one for an active account."""
    customer = _make_customer(db_session, phone="+919000000011")
    stale_phone = "+919000099999"  # what was baked into the task's own arguments at queue time

    log = whatsapp_service.send_template(
        db_session, fake_whatsapp, to_phone=stale_phone, template_name="order_confirmed",
        params={"order_id": "order-1"}, customer_id=customer.id,
    )
    assert log.status == WhatsAppStatus.SENT
    assert fake_whatsapp.sent[0]["to_phone"] == customer.phone
    assert fake_whatsapp.sent[0]["to_phone"] != stale_phone
