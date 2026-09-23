"""Email channel — Master Plan WP19 done-when checks. Mirrors
test_whatsapp.py's structure (WP07) closely — same send/log/retry
contract, SMTP client in place of the WhatsApp Cloud API client.
"""
import pytest
from sqlalchemy import select

from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.notifications import service as email_service
from app.modules.notifications.client import EmailSendError
from app.modules.notifications.models import EmailLog, EmailStatus
from app.modules.notifications.templates import EMAIL_TEMPLATE_REGISTRY, get_email_template_spec


def _make_customer(db_session, phone="+919000091001", email="active@example.com", is_active=True) -> Customer:
    customer = Customer(
        phone=phone, email=email, is_guest=False, is_verified=True, is_active=is_active, phone_verified_at=utcnow()
    )
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def test_registry_has_the_order_lifecycle_templates():
    for name in ["order_confirmed", "order_shipped", "order_delivered", "order_cancelled", "refund_processed"]:
        assert name in EMAIL_TEMPLATE_REGISTRY


def test_unregistered_template_raises():
    with pytest.raises(ValueError):
        get_email_template_spec("not_a_real_template")


def test_send_email_success_logs_sent(db_session, fake_email):
    log = email_service.send_email(
        db_session, fake_email, to_email="shopper@example.com", template_name="order_confirmed",
        context={"order_id": "order-123", "customer_name": "Priya", "total": 500.0},
    )
    assert log.status == EmailStatus.SENT
    assert fake_email.sent[0]["to_email"] == "shopper@example.com"
    assert fake_email.sent[0]["subject"] == "Order Confirmed — #order-123"
    assert "Priya" in fake_email.sent[0]["html_body"]

    row = db_session.execute(select(EmailLog).where(EmailLog.id == log.id)).scalar_one()
    assert row.status == EmailStatus.SENT
    assert row.to_email == "shopper@example.com"


def test_send_failure_is_logged_and_reraised_for_the_celery_task_to_retry(db_session, fake_email):
    fake_email.should_fail = True
    with pytest.raises(EmailSendError):
        email_service.send_email(
            db_session, fake_email, to_email="fails@example.com", template_name="order_confirmed",
            context={"order_id": "order-1", "customer_name": "X", "total": 100.0},
        )
    row = db_session.execute(select(EmailLog).where(EmailLog.to_email == "fails@example.com")).scalar_one()
    assert row.status == EmailStatus.FAILED
    assert row.error_message


def test_missing_context_key_for_subject_raises_value_error(db_session, fake_email):
    """order_confirmed's subject template needs `order_id` — a missing key
    is a caller bug (wrapped as ValueError, same contract
    whatsapp_service.send_template uses for a missing param), not a
    transient send failure."""
    with pytest.raises(ValueError):
        email_service.send_email(
            db_session, fake_email, to_email="x@example.com", template_name="order_confirmed",
            context={"customer_name": "X", "total": 100.0},
        )


def test_celery_task_retries_on_transient_send_failure(db_session, fake_email, monkeypatch):
    from app.db import session as db_session_module
    from app.tasks.notification_tasks import send_email_template

    fake_email.should_fail = True
    monkeypatch.setattr(db_session_module, "SessionLocal", lambda: db_session)

    retry_calls = []
    monkeypatch.setattr(
        send_email_template, "retry", lambda *a, exc=None, **k: retry_calls.append(exc) or Exception("stop-retry-loop")
    )

    with pytest.raises(Exception, match="stop-retry-loop"):
        send_email_template.apply(
            kwargs={
                "to": "+919000000004", "template_name": "order_confirmed",
                "context": {"order_id": "order-1", "customer_name": "X", "total": 100.0},
            }
        ).get()

    assert len(retry_calls) == 1
    assert isinstance(retry_calls[0], EmailSendError)


def test_celery_task_bad_template_name_logs_and_does_not_raise(db_session, monkeypatch):
    """An unregistered template is a caller bug — dropped, not retried
    forever (same contract as send_whatsapp_template)."""
    from app.db import session as db_session_module
    from app.tasks.notification_tasks import send_email_template

    monkeypatch.setattr(db_session_module, "SessionLocal", lambda: db_session)

    result = send_email_template.apply(
        kwargs={"to": "x@example.com", "template_name": "not_real", "context": {}}
    )
    result.get()  # must not raise


def test_smtp_email_sender_sends_via_smtplib(monkeypatch):
    """Exercised directly against a fake smtplib.SMTP, the one thing worth
    testing without a real network connection — same reasoning
    fake_gateway.py gives for testing RazorpayGateway.verify_webhook_signature
    directly rather than only through a fake."""
    import smtplib
    import ssl

    from app.modules.notifications.client import SMTPEmailSender

    sent_messages = []
    starttls_calls = []

    class _FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host, self.port = host, port

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context=None):
            starttls_calls.append(context)

        def login(self, username, password):
            pass

        def send_message(self, message):
            sent_messages.append(message)

    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)

    sender = SMTPEmailSender(
        host="smtp.example.com", port=587, username="user", password="pw",
        from_address="orders@example.com", use_tls=True,
    )
    sender.send(to_email="shopper@example.com", subject="Hello", html_body="<p>Hi</p>")

    assert len(sent_messages) == 1

    # N1 pentest fix: starttls() must be called with a real,
    # certificate-and-hostname-verifying context — smtplib's own
    # default when context is omitted (ssl._create_stdlib_context())
    # disables both, letting anyone on the network path impersonate
    # the mail server undetected.
    assert len(starttls_calls) == 1
    context = starttls_calls[0]
    assert context is not None
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert sent_messages[0]["To"] == "shopper@example.com"
    assert sent_messages[0]["Subject"] == "Hello"
    assert sent_messages[0]["From"] == "orders@example.com"


def test_smtp_email_sender_wraps_failure(monkeypatch):
    import smtplib

    from app.modules.notifications.client import EmailSendError, SMTPEmailSender

    class _FailingSMTP:
        def __init__(self, host, port, timeout=None):
            pass

        def __enter__(self):
            raise smtplib.SMTPConnectError(421, "connection refused")

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(smtplib, "SMTP", _FailingSMTP)

    sender = SMTPEmailSender(
        host="smtp.example.com", port=587, username="", password="",
        from_address="orders@example.com", use_tls=False,
    )
    with pytest.raises(EmailSendError):
        sender.send(to_email="shopper@example.com", subject="Hello", html_body="<p>Hi</p>")


# --- N4 pentest fix: a redelivered Celery task must not send twice ---------


def test_same_celery_task_id_does_not_send_twice(db_session, fake_email):
    first = email_service.send_email(
        db_session, fake_email, to_email="dedup@example.com", template_name="order_confirmed",
        context={"order_id": "order-1", "customer_name": "X", "total": 100.0}, celery_task_id="task-abc-123",
    )
    assert first.status == EmailStatus.SENT
    assert len(fake_email.sent) == 1

    second = email_service.send_email(
        db_session, fake_email, to_email="dedup@example.com", template_name="order_confirmed",
        context={"order_id": "order-1", "customer_name": "X", "total": 100.0}, celery_task_id="task-abc-123",
    )
    assert second.id == first.id
    assert len(fake_email.sent) == 1


def test_a_queued_but_never_sent_task_id_is_retried_not_skipped(db_session, fake_email):
    stuck = EmailLog(
        to_email="stuck@example.com", template_name="order_confirmed", status=EmailStatus.QUEUED,
        celery_task_id="task-stuck",
    )
    db_session.add(stuck)
    db_session.commit()

    result = email_service.send_email(
        db_session, fake_email, to_email="stuck@example.com", template_name="order_confirmed",
        context={"order_id": "order-1", "customer_name": "X", "total": 100.0}, celery_task_id="task-stuck",
    )
    assert result.status == EmailStatus.SENT
    assert len(fake_email.sent) == 1


# --- N8 pentest fix: a queued send must re-check account status --------------


def test_send_is_skipped_for_an_inactive_customer(db_session, fake_email):
    """A pentest pass found a queued send used the original address
    baked into the task's own arguments even after the account had
    since been anonymised/deactivated — nothing re-checked account
    status at send time."""
    customer = _make_customer(db_session, phone="+919000091002", email="deleted@example.com", is_active=False)

    result = email_service.send_email(
        db_session, fake_email, to_email=customer.email, template_name="order_confirmed",
        context={"order_id": "order-1", "customer_name": "X", "total": 100.0}, customer_id=customer.id,
    )
    assert result is None
    assert fake_email.sent == []
    assert db_session.query(EmailLog).filter_by(customer_id=customer.id).count() == 0


def test_send_uses_the_customers_current_email_not_the_queued_one(db_session, fake_email):
    customer = _make_customer(db_session, phone="+919000091003", email="current@example.com")
    stale_email = "stale-queued@example.com"

    log = email_service.send_email(
        db_session, fake_email, to_email=stale_email, template_name="order_confirmed",
        context={"order_id": "order-1", "customer_name": "X", "total": 100.0}, customer_id=customer.id,
    )
    assert log.status == EmailStatus.SENT
    assert fake_email.sent[0]["to_email"] == customer.email
    assert fake_email.sent[0]["to_email"] != stale_email
