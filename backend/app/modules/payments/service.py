"""Payment order creation + webhook processing.

Ref: Master Plan WP06-T32/T33/T34/T36 — order id round-trips (T32), PAY-1/
PAY-2 under replayed webhooks (T33), PAY-5 with the COD token-advance
toggle on/off (T34), PAY-3 failed-payment retry with cart retention (T36).
"""
import hashlib
import json

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.cart.models import Cart
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.service import transition_order_status
from app.modules.payments.gateway import PaymentGateway
from app.modules.payments.models import Payment, PaymentStatus, WebhookLog
from app.modules.payments.schemas import CreatePaymentOrderOut
from app.tasks.notification_tasks import send_whatsapp_template


def create_payment_order(db: Session, *, order: Order, gateway: PaymentGateway) -> CreatePaymentOrderOut:
    """WP06-T32 — the Razorpay order id round-trips to the frontend so it
    can open the Checkout widget."""
    if order.status != OrderStatus.PLACED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This order is not awaiting payment")

    payment = db.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one_or_none()
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No payment record for this order")
    if payment.status == PaymentStatus.PAID:
        raise HTTPException(status.HTTP_409_CONFLICT, "This order has already been paid")

    gateway_order = gateway.create_order(amount_rupees=float(payment.amount), receipt=order.id)
    payment.razorpay_order_id = gateway_order.gateway_order_id
    db.commit()

    return CreatePaymentOrderOut(
        razorpay_order_id=gateway_order.gateway_order_id,
        razorpay_key_id=get_settings().RAZORPAY_KEY_ID,
        amount_paise=gateway_order.amount,
        currency=gateway_order.currency,
    )


def _clear_customer_cart(db: Session, customer_id: str) -> None:
    cart = db.execute(select(Cart).where(Cart.customer_id == customer_id)).scalar_one_or_none()
    if cart is None:
        return
    for item in list(cart.items):
        db.delete(item)
    cart.coupon_code = None


def handle_webhook_event(db: Session, *, gateway: PaymentGateway, payload_body: bytes, signature: str) -> None:
    if not gateway.verify_webhook_signature(payload_body=payload_body, signature=signature):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid webhook signature")

    data = json.loads(payload_body)
    event_type = data.get("event", "")
    payload_hash = hashlib.sha256(payload_body).hexdigest()

    # PAY-2 — a replayed delivery of the exact same webhook payload hits
    # this unique constraint and is treated as a no-op, never processed
    # twice. A SAVEPOINT lets us detect the collision without poisoning
    # the outer transaction.
    try:
        with db.begin_nested():
            db.add(WebhookLog(source="razorpay", event_type=event_type, payload_hash=payload_hash, payload=payload_body.decode()))
            db.flush()
    except IntegrityError:
        return  # already processed this exact delivery

    entity = data.get("payload", {}).get("payment", {}).get("entity", {})
    razorpay_order_id = entity.get("order_id")
    razorpay_payment_id = entity.get("id")
    if not razorpay_order_id:
        db.commit()
        return

    payment = db.execute(
        select(Payment).where(Payment.razorpay_order_id == razorpay_order_id)
    ).scalar_one_or_none()
    if payment is None:
        db.commit()
        return

    if event_type == "payment.captured":
        # Extra defense-in-depth beyond the WebhookLog dedupe above: even a
        # *different* webhook delivery that ultimately reports the same
        # already-PAID payment must not re-run the confirm/clear-cart side
        # effects a second time.
        if payment.status != PaymentStatus.PAID:
            payment.status = PaymentStatus.PAID
            payment.razorpay_payment_id = razorpay_payment_id
            order = db.get(Order, payment.order_id)
            if order is not None and order.status == OrderStatus.PLACED:
                transition_order_status(db, order, OrderStatus.CONFIRMED, staff_id=None)
                if order.customer_id:
                    _clear_customer_cart(db, order.customer_id)
            db.commit()
            if order is not None and order.customer_id:
                customer = db.get(Customer, order.customer_id)
                if customer is not None:
                    send_whatsapp_template.delay(
                        to=customer.phone, template_name="order_confirmed", params={"order_id": order.id}
                    )
        else:
            db.commit()
    elif event_type == "payment.failed":
        # PAY-3 — the order simply stays PLACED (retryable); the cart is
        # never touched, so its contents are retained for a retry.
        payment.status = PaymentStatus.FAILED
        db.commit()
    else:
        db.commit()
