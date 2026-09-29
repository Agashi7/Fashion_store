"""F74 — cancelling a *paid* order refunds the captured payment through the
gateway, and a payment captured after an order was already cancelled (the
F70 auto-expiry racing a slow shopper) is refunded straight back."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.time import utcnow
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderStatus, OrderStatusLog
from app.modules.payments import service as payment_service
from app.modules.payments.gateway import PaymentGateway
from app.modules.payments.models import Payment, PaymentStatus
from tests.test_payments import (
    _captured_webhook,
    _make_customer,
    _place_prepaid_order,
    _seed_product,
)


def _paid_order(db_session, fake_gateway, *, slug, phone):
    """A prepaid order taken all the way to CONFIRMED via the real
    create-payment-order + captured-webhook path."""
    customer = _make_customer(db_session, phone=phone)
    product = _seed_product(db_session, price=1000, stock=5, slug=slug)
    order = _place_prepaid_order(db_session, customer, product, qty=1)
    payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    body = _captured_webhook(payment.razorpay_order_id, int(round(float(payment.amount) * 100)), f"pay_{slug}")
    payment_service.handle_webhook_event(db_session, gateway=fake_gateway, payload_body=body, signature="x")
    db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    return customer, order


class _ExplodingGateway(PaymentGateway):
    def create_order(self, **kw):
        raise AssertionError

    def verify_webhook_signature(self, **kw):
        return True

    def refund_payment(self, **kw):
        raise HTTPException(502, "Could not reach the payment gateway — please try again shortly.")


def test_cancelling_a_paid_order_refunds_the_captured_payment(db_session, fake_gateway):
    customer, order = _paid_order(db_session, fake_gateway, slug="cr-a", phone="+919000074001")

    order_service.self_service_cancel(db_session, order, customer_id=customer.id, gateway=fake_gateway)

    db_session.refresh(order)
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert order.status == OrderStatus.CANCELLED
    assert payment.status == PaymentStatus.REFUNDED
    assert len(fake_gateway.refunds) == 1 and fake_gateway.refunds[0].amount == int(round(float(payment.amount) * 100))
    note = db_session.execute(
        select(OrderStatusLog.note).where(OrderStatusLog.order_id == order.id, OrderStatusLog.status == OrderStatus.CANCELLED)
    ).scalar_one()
    assert "refunded to the original payment method" in note


def test_gateway_failure_leaves_the_paid_order_uncancelled_and_unrefunded(db_session, fake_gateway):
    customer, order = _paid_order(db_session, fake_gateway, slug="cr-b", phone="+919000074002")

    with pytest.raises(HTTPException) as exc:
        order_service.self_service_cancel(db_session, order, customer_id=customer.id, gateway=_ExplodingGateway())
    assert exc.value.status_code == 502

    db_session.rollback()
    db_session.refresh(order)
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert order.status == OrderStatus.CONFIRMED
    assert payment.status == PaymentStatus.PAID


def test_a_retry_after_the_refund_committed_does_not_refund_twice(db_session, fake_gateway):
    """The refund commits before the cancellation does; if the cancel then
    fails, retrying must skip the refund (payment is already REFUNDED)."""
    customer, order = _paid_order(db_session, fake_gateway, slug="cr-c", phone="+919000074003")

    order_service.refund_captured_payment_on_cancel(db_session, order, gateway=fake_gateway)
    assert len(fake_gateway.refunds) == 1

    order_service.self_service_cancel(db_session, order, customer_id=customer.id, gateway=fake_gateway)
    assert len(fake_gateway.refunds) == 1
    db_session.refresh(order)
    assert order.status == OrderStatus.CANCELLED


def test_cancelling_a_captured_order_without_a_gateway_fails_closed(db_session, fake_gateway):
    customer, order = _paid_order(db_session, fake_gateway, slug="cr-d", phone="+919000074004")
    with pytest.raises(HTTPException) as exc:
        order_service.self_service_cancel(db_session, order, customer_id=customer.id)
    assert exc.value.status_code == 503
    db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED


def test_cancelling_an_unpaid_order_sends_no_refund(db_session, fake_gateway):
    customer = _make_customer(db_session, phone="+919000074005")
    product = _seed_product(db_session, price=1000, stock=5, slug="cr-e")
    order = _place_prepaid_order(db_session, customer, product, qty=1)
    order_service.self_service_cancel(db_session, order, customer_id=customer.id, gateway=fake_gateway)
    assert fake_gateway.refunds == []


def test_an_illegal_cancel_never_sends_a_refund(db_session, fake_gateway):
    """A shipped order can't be cancelled (409) — and must not be refunded on
    the way to that 409."""
    customer, order = _paid_order(db_session, fake_gateway, slug="cr-f", phone="+919000074006")
    for step in (OrderStatus.PACKED, OrderStatus.SHIPPED):
        order_service.transition_order_status(db_session, order, step)
    db_session.commit()

    with pytest.raises(HTTPException) as exc:
        order_service.refund_captured_payment_on_cancel(db_session, order, gateway=fake_gateway)
    assert exc.value.status_code == 409
    assert fake_gateway.refunds == []


def test_admin_status_route_refunds_a_paid_order_on_cancel(client, db_session, fake_gateway):
    from app.core.security import TokenAudience, TokenType, create_token, hash_password
    from app.modules.staff.models import Staff, StaffRole

    _, order = _paid_order(db_session, fake_gateway, slug="cr-g", phone="+919000074007")
    staff = Staff(name="S", phone="+919000074099", password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")

    resp = client.patch(
        f"/api/v1/orders/admin/{order.id}/status", json={"status": "cancelled"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    assert resp.json()["payment_status"] == "refunded"
    assert len(fake_gateway.refunds) == 1


def test_a_payment_captured_after_auto_expiry_is_refunded_not_kept(db_session, fake_gateway):
    """The F70 expiry job cancels an unpaid order at 30 minutes; a shopper who
    then pays at minute 31 must get that money straight back."""
    customer = _make_customer(db_session, phone="+919000074008")
    product = _seed_product(db_session, price=1000, stock=5, slug="cr-h")
    order = _place_prepaid_order(db_session, customer, product, qty=1)
    payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    order.created_at = utcnow() - timedelta(minutes=120)
    db_session.commit()
    assert order_service.expire_stale_placed_orders(db_session) == 1
    db_session.refresh(order)
    assert order.status == OrderStatus.CANCELLED

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    body = _captured_webhook(payment.razorpay_order_id, int(round(float(payment.amount) * 100)), "pay_late")
    payment_service.handle_webhook_event(db_session, gateway=fake_gateway, payload_body=body, signature="x")

    db_session.refresh(payment)
    db_session.refresh(order)
    assert order.status == OrderStatus.CANCELLED
    assert payment.status == PaymentStatus.REFUNDED
    assert len(fake_gateway.refunds) == 1
