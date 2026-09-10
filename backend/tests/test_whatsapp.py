"""WhatsApp notifications — Master Plan WP07-T37/T38 done-when checks."""
import pytest
from sqlalchemy import select

from app.modules.whatsapp import service as whatsapp_service
from app.modules.whatsapp.client import WhatsAppSendError
from app.modules.whatsapp.models import WhatsAppLog, WhatsAppStatus
from app.modules.whatsapp.templates import TEMPLATE_REGISTRY, get_template_spec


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
