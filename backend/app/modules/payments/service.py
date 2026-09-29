"""Payment order creation + webhook processing.

Ref: Master Plan WP06-T32/T33/T34/T36 — order id round-trips (T32), PAY-1/
PAY-2 under replayed webhooks (T33), PAY-5 with the COD token-advance
toggle on/off (T34), PAY-3 failed-payment retry with cart retention (T36).
"""
import hashlib
import json
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.cart.models import Cart
from app.modules.orders.models import Order, OrderStatus, OrderStatusLog
from app.modules.orders.notifications import notify_order_status
from app.modules.orders.service import transition_order_status
from app.modules.payments.gateway import PaymentGateway
from app.modules.payments.models import Payment, PaymentStatus, PaymentType, WebhookLog
from app.modules.payments.schemas import CreatePaymentOrderOut

logger = get_logger(__name__)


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

    # A pentest pass flagged that `payment.amount` — frozen at order
    # placement — was trusted as-is here with no re-check against what
    # the order actually owes. No path was found that can currently
    # drift the two apart, but "nothing does this today" isn't the
    # same guarantee as "nothing ever could" for the one number that
    # decides how much Razorpay is told to charge. Asserting it here
    # turns any future drift bug into a loud, refused request instead
    # of a silently wrong charge.
    # F57 — `order.total` is the pre-wallet order value; what's actually
    # collectible through a gateway is that minus whatever wallet balance
    # already covered at placement (orders/service.py::place_order sets
    # both `payment.amount` and `order.wallet_amount_used` from the same
    # `payable_total`, so this re-derives the same number independently
    # rather than trusting payment.amount circularly).
    payable_total = Decimal(str(order.total)) - Decimal(str(order.wallet_amount_used))
    if payment.payment_type == PaymentType.COD_TOKEN_ADVANCE:
        # A pentest pass found this instead recomputed `expected_amount`
        # from `settings_row.cod_token_advance_amount` — the *current*
        # value of a live, owner-editable setting. `payment.amount` was
        # correctly fixed at placement from whatever the setting was at
        # that moment (orders/service.py::place_order); a later change to
        # the setting doesn't retroactively change what this specific,
        # already-placed order owes, so recomputing against it here
        # permanently 409'd every advance order placed before the change
        # (an order for ₹50 could no longer be paid once the setting
        # moved to ₹100). What must hold regardless of when the setting
        # was last changed is that a token advance never exceeds what's
        # actually payable and is a real, positive amount — the same
        # drift protection this check exists for, without pinning a
        # historical payment to a value that was never meant to be
        # static.
        payment_amount = Decimal(str(payment.amount))
        amount_is_valid = 0 < payment_amount <= payable_total
    else:
        amount_is_valid = Decimal(str(payment.amount)) == payable_total
    if not amount_is_valid:
        logger.error(
            "payment_amount_mismatch",
            extra={"order_id": order.id, "payment_amount": str(payment.amount), "payable_total": str(payable_total)},
        )
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This order's payment amount could not be verified. Please contact support."
        )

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


def _handle_refund_event(db: Session, event_type: str, data: dict) -> None:
    """A pentest pass found nothing listened for refund outcomes. Razorpay
    usually accepts a refund request as *pending* and settles it later, so
    "the API call succeeded" (all `refund_payment` can know) is not "the
    customer has their money": a refund that fails afterwards stayed
    recorded as REFUNDED forever with nobody told.

    `refund.processed` needs no state change. `refund.failed` means the
    money is still with the store: for a cancellation refund the payment is
    put back to PAID — a PAID payment on a CANCELLED order is exactly the
    "needs a manual refund" state staff can see — and the order's history
    gets a note. A failed *return* refund (matched by its gateway refund
    id) is only logged and noted: its Return row is staff-owned."""
    from app.modules.returns.models import Return

    refund = data.get("payload", {}).get("refund", {}).get("entity", {})
    refund_id = refund.get("id")
    gateway_payment_id = refund.get("payment_id")
    if event_type == "refund.processed":
        logger.info("gateway_refund_processed", extra={"refund_id": refund_id, "payment_id": gateway_payment_id})
        db.commit()
        return

    logger.error(
        "gateway_refund_failed_manual_action_required",
        extra={"refund_id": refund_id, "payment_id": gateway_payment_id},
    )
    payment = (
        db.execute(select(Payment).where(Payment.razorpay_payment_id == gateway_payment_id)).scalars().first()
        if gateway_payment_id else None
    )
    if payment is not None:
        is_return_refund = refund_id is not None and db.execute(
            select(Return.id).where(Return.gateway_refund_id == refund_id)
        ).first() is not None
        if not is_return_refund and payment.status == PaymentStatus.REFUNDED:
            payment.status = PaymentStatus.PAID
        order = db.get(Order, payment.order_id)
        if order is not None:
            db.add(
                OrderStatusLog(
                    order_id=order.id, status=order.status, changed_by_staff_id=None,
                    note=f"Refund {refund_id} failed at the payment gateway — refund this customer manually",
                )
            )
    db.commit()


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

    if event_type in ("refund.processed", "refund.failed"):
        _handle_refund_event(db, event_type, data)
        return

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
        #
        # A pentest pass also found a capture event for an already
        # REFUNDED / PARTIALLY_REFUNDED payment (a re-delivery with
        # different bytes, so the dedupe above doesn't catch it) fell into
        # this same branch: it flipped the payment back to PAID and, on a
        # cancelled order, sent a *second* refund. A settled payment is
        # never re-processed.
        if payment.status in (PaymentStatus.REFUNDED, PaymentStatus.PARTIALLY_REFUNDED):
            logger.warning(
                "webhook_capture_ignored_settled_payment",
                extra={"order_id": payment.order_id, "payment_status": payment.status.value},
            )
            db.commit()
            return
        if payment.status != PaymentStatus.PAID:
            # A pentest pass found this branch trusted ANY validly-signed
            # payment.captured event as full proof the order was paid in
            # full — the captured amount itself was never checked against
            # what's actually owed. A partial or under-captured payment
            # (a real Razorpay scenario, not just hypothetical) would
            # still flip the order to CONFIRMED and clear the cart.
            # `amount` on the webhook entity is paise, same unit
            # `RazorpayGateway.create_order` requested in the first
            # place, so a legitimate full capture always matches exactly.
            captured_amount_paise = entity.get("amount")
            expected_amount_paise = int(round(float(payment.amount) * 100))
            if captured_amount_paise != expected_amount_paise:
                # Refuse to auto-confirm on a mismatch — log it loudly for
                # staff to reconcile by hand (the admin order-status
                # route) rather than silently treating an under-capture
                # as settled in full. The delivery itself is still
                # acknowledged (200 OK / db.commit()) since it's genuine,
                # signed Razorpay traffic — just not sufficient proof of
                # full payment.
                logger.error(
                    "webhook_amount_mismatch",
                    extra={
                        "order_id": payment.order_id, "razorpay_payment_id": razorpay_payment_id,
                        "captured_amount_paise": captured_amount_paise, "expected_amount_paise": expected_amount_paise,
                    },
                )
                db.commit()
                return

            payment.status = PaymentStatus.PAID
            payment.razorpay_payment_id = razorpay_payment_id
            order = db.get(Order, payment.order_id)
            late_refund_amount: Decimal | None = None
            if order is not None and order.status == OrderStatus.PLACED:
                transition_order_status(db, order, OrderStatus.CONFIRMED, staff_id=None)
                if order.customer_id:
                    _clear_customer_cart(db, order.customer_id)
            elif order is not None and order.status == OrderStatus.CANCELLED:
                # A pentest pass found a payment captured *after* its order
                # was cancelled — most commonly the F70 auto-expiry cancelled
                # an unpaid order at minute 30 and the shopper then paid at
                # minute 31 — was recorded as PAID on a cancelled order:
                # the store kept money for an order that will never ship.
                # Refund it straight back through the gateway. If the
                # gateway is unreachable this raises before commit, rolling
                # back the WebhookLog row too, so Razorpay's own webhook
                # retry re-delivers and tries again rather than the refund
                # being silently dropped.
                late_refund_amount = Decimal(str(payment.amount))
                refund = gateway.refund_payment(
                    payment_id=razorpay_payment_id, amount_rupees=float(late_refund_amount)
                )
                payment.status = PaymentStatus.REFUNDED
                logger.warning(
                    "late_payment_refunded_for_cancelled_order",
                    extra={
                        "order_id": order.id, "razorpay_payment_id": razorpay_payment_id,
                        "gateway_refund_id": refund.gateway_refund_id,
                    },
                )
            db.commit()
            if order is not None:
                if late_refund_amount is not None:
                    from app.modules.returns.service import notify_refund_processed

                    notify_refund_processed(db, order, late_refund_amount)
                else:
                    notify_order_status(db, order)  # only after commit — see orders/notifications.py
        else:
            db.commit()
    elif event_type == "payment.authorized":
        # Nothing here captures an authorized payment. If the Razorpay
        # account is not set to auto-capture, payments sit authorized and
        # the order never confirms (Razorpay eventually returns the money on
        # its own) — surfaced loudly so it is noticed and the account
        # setting fixed, rather than failing silently.
        logger.warning(
            "payment_authorized_not_captured",
            extra={"order_id": payment.order_id, "razorpay_payment_id": razorpay_payment_id},
        )
        db.commit()
    elif event_type == "payment.failed":
        # PAY-3 — the order simply stays PLACED (retryable); the cart is
        # never touched, so its contents are retained for a retry.
        #
        # A pentest pass found this set FAILED unconditionally. Razorpay
        # routinely sends `payment.failed` for a shopper's *first* attempt
        # and `payment.captured` for the retry that then succeeded, and
        # deliveries can arrive out of order — a late failure event
        # overwrote a genuinely PAID payment with FAILED. That left a
        # confirmed order with a "failed" payment, and cancelling it then
        # skipped the F74 gateway refund (which only refunds PAID
        # payments), silently keeping the customer's money. Only a payment
        # that hasn't settled can be marked failed.
        if payment.status in (PaymentStatus.PENDING, PaymentStatus.AUTHORIZED, PaymentStatus.FAILED):
            payment.status = PaymentStatus.FAILED
        else:
            logger.warning(
                "webhook_failure_ignored_settled_payment",
                extra={"order_id": payment.order_id, "payment_status": payment.status.value},
            )
        db.commit()
    else:
        db.commit()
