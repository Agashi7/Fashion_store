"""Return / exchange requests — Reconciled Spec Module 4.4, 10.6.

Ref: Master Plan WP12. Business rules use the REV- prefix from the Master
Plan's own business-rules category list:

    REV-1 — a return can only be requested for a DELIVERED order, within
    the owner-configured return window (store_settings.return_window_days,
    default 7) counted from the DELIVERED status log entry, not from
    order placement.
    REV-2 — at most one active (requested/approved/refunded) return per
    order item — no duplicate/concurrent requests for the same line.
    REV-3 — refund routing: a prepaid order refunds through the payment
    gateway; a COD order (cash was never captured by the gateway to
    begin with) goes to store credit instead.
"""
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderItem, OrderStatus
from app.modules.payments.gateway import PaymentGateway
from app.modules.payments.models import Payment, PaymentStatus, PaymentType
from app.modules.returns.models import RefundType, Return, ReturnReason, ReturnStatus
from app.modules.settings.service import get_or_create_settings
from app.modules.wallet.models import WalletTransactionType
from app.modules.wallet.service import post_wallet_entry
from app.tasks.notification_tasks import send_email_template, send_whatsapp_template

# Every status a return can be in before it's "done" one way or another —
# used by REV-2's duplicate-request guard.
_ACTIVE_RETURN_STATUSES = (ReturnStatus.REQUESTED, ReturnStatus.APPROVED, ReturnStatus.REFUNDED)


def get_delivered_at(order: Order):
    """The order's own DELIVERED status-log entry, not order.created_at —
    the return window (REV-1) counts from delivery, not from placement."""
    delivered_logs = [log.changed_at for log in order.status_logs if log.status == OrderStatus.DELIVERED]
    return max(delivered_logs) if delivered_logs else None


def validate_return_eligibility(db: Session, *, order: Order, customer_id: str, order_item_id: str) -> OrderItem:
    """Checks-only, no writes — every REV-1/REV-2 guard `request_return`
    itself needs, split out so the router can call this *before*
    uploading a return photo. A pentest pass found the photo previously
    uploaded to Cloudinary before any of these checks ran: a stranger's
    return request against someone else's order still stored a file in
    that victim order's folder before the 404 below ever fired. Returns
    the validated `OrderItem` so a caller that already has it (this
    function's own other caller, `request_return`) doesn't have to
    re-fetch it."""
    if order.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    if order.status != OrderStatus.DELIVERED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only delivered orders can be returned")

    delivered_at = get_delivered_at(order)
    settings_row = get_or_create_settings(db)
    if delivered_at is None or utcnow() > delivered_at + timedelta(days=settings_row.return_window_days):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"The return window ({settings_row.return_window_days} days from delivery) has closed for this order",
        )

    order_item = db.get(OrderItem, order_item_id)
    if order_item is None or order_item.order_id != order.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order item not found")

    # `.first()`, not `.scalar_one_or_none()` — a pentest pass found two
    # requests submitted at once could both pass this check and both
    # insert (nothing serialized them, see the model's own comment on
    # the partial unique index below), leaving two active rows for the
    # same item. `scalar_one_or_none()` on that state raised a raw
    # `MultipleResultsFound` -> 500 on every request afterward; `.first()`
    # degrades gracefully instead, still rejecting with the same 409.
    existing = db.execute(
        select(Return).where(
            Return.order_item_id == order_item_id, Return.status.in_(_ACTIVE_RETURN_STATUSES)
        )
    ).scalars().first()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A return request already exists for this item")

    return order_item


def request_return(
    db: Session,
    *,
    order: Order,
    customer_id: str,
    order_item_id: str,
    reason: ReturnReason,
    photo_url: str | None,
) -> Return:
    """Does not commit internally on failure paths (raises before any
    write); on success it commits and returns the created row — a
    customer self-service action with no staff attribution to audit,
    same as orders/service.py::self_service_cancel.

    Re-validates via `validate_return_eligibility` even though the
    router is expected to have already called it once before uploading
    a photo — cheap given the rows are already loaded/cached, and it's
    the only thing guarding the (tiny) window between that pre-check
    and this actual write, same reasoning as the SAVEPOINT below.
    """
    validate_return_eligibility(db, order=order, customer_id=customer_id, order_item_id=order_item_id)

    ret = Return(order_id=order.id, order_item_id=order_item_id, reason=reason, photo_url=photo_url)
    try:
        # The check above is still the fast, common-case path — this
        # SAVEPOINT only matters for the race it can't close on its own:
        # two requests checking at once both see no existing row and
        # both reach here. The database's own partial unique index
        # (`uq_returns_active_order_item`, see the model's comment) is
        # the actual guard; catching its `IntegrityError` here turns the
        # loser into the same clean 409 the check above already gives
        # the non-racing case, instead of a raw 500. Same pattern as
        # payments/service.py::handle_webhook_event's replay guard and
        # wishlist/service.py::add_to_wishlist's own insert race fix.
        with db.begin_nested():
            db.add(ret)
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "A return request already exists for this item") from None

    db.commit()
    db.refresh(ret)
    return ret


def get_return_or_404(db: Session, return_id: str) -> Return:
    ret = db.get(Return, return_id)
    if ret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Return request not found")
    return ret


def list_customer_returns(db: Session, customer_id: str) -> list[Return]:
    stmt = (
        select(Return)
        .join(Order, Return.order_id == Order.id)
        .where(Order.customer_id == customer_id)
        .order_by(Return.requested_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def list_returns_admin(db: Session, *, status_filter: ReturnStatus | None = None) -> list[Return]:
    stmt = select(Return).order_by(Return.requested_at.desc())
    if status_filter is not None:
        stmt = stmt.where(Return.status == status_filter)
    return list(db.execute(stmt).scalars().all())


def resolve_return(
    db: Session,
    return_id: str,
    *,
    approve: bool,
    refund_type: RefundType | None,
    note: str | None,
    gateway: PaymentGateway,
    staff_id: str,
) -> tuple[Return, Decimal | None]:
    """Does not commit — the caller (returns/router.py) commits this
    alongside its own audit_log row (RBAC-3 pattern: mutation and audit
    commit or roll back together). The gateway refund call itself, like
    payments/service.py's order creation, happens before that commit; a
    network failure there raises and rolls back the status/refund_type
    changes made here too.

    Returns (the updated Return row, the amount refunded/credited —
    None only for a rejection) so the router can send the
    refund_processed WhatsApp notification only after commit, without
    needing to re-derive the amount itself.
    """
    # `with_for_update()`, not `get_return_or_404`'s plain `db.get` — a
    # pentest pass found this was a check-then-act with nothing
    # serializing two concurrent approvals (a staff double-click, or two
    # staff on the same queue): both could read status REQUESTED, both
    # send the refund, both mark it REFUNDED. Row-locked the same way
    # coupons/service.py::redeem_coupon locks the coupon row before its
    # own re-check — the second request blocks until the first commits
    # or rolls back, then re-reads status and hits the 409 below instead
    # of a second payout.
    ret = db.execute(select(Return).where(Return.id == return_id).with_for_update()).scalar_one_or_none()
    if ret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Return request not found")
    if ret.status != ReturnStatus.REQUESTED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This return has already been {ret.status.value}")

    if not approve:
        ret.status = ReturnStatus.REJECTED
        ret.resolution_note = note
        ret.resolved_at = utcnow()
        db.flush()
        return ret, None

    order = db.get(Order, ret.order_id)
    order_item = db.get(OrderItem, ret.order_item_id)
    payment = db.execute(select(Payment).where(Payment.order_id == ret.order_id)).scalar_one_or_none()

    # REV-3 default, overridable by staff (e.g. a COD order the owner
    # wants refunded by hand outside the gateway is still store_credit
    # here — v1 has no manual-cash-refund status distinct from credit).
    effective_refund_type = refund_type or (
        RefundType.GATEWAY_REFUND
        if payment and payment.payment_type == PaymentType.PREPAID_FULL
        else RefundType.STORE_CREDIT
    )

    # The item's own line total, not the order total — a return is
    # per order-item, and most orders have more than one. Refunding/
    # crediting only the taxable line total (not a proportional share of
    # GST) is a simplification neither source document resolves;
    # flagging it here rather than guessing at a tax allocation rule.
    #
    # `price_at_purchase` is the pre-discount list price; subtracting
    # this line's own snapshotted share of the order's coupon discount
    # (OrderItem.discount_amount, set once at placement — see its own
    # comment) refunds what the shopper actually paid for this line, not
    # what it would have cost with no coupon applied. A pentest pass
    # found the un-subtracted version let a discounted order refund more
    # than it was ever paid for — proved live: a Rs 1696 order (Rs 2000
    # list, a Rs 400 coupon) credited the full Rs 2000 back on return.
    refund_amount = (
        Decimal(str(order_item.price_at_purchase)) * order_item.quantity
        - Decimal(str(order_item.discount_amount))
    )
    # Defensive floor: `apportion_discount_by_scope` never assigns a
    # line more than its own list total under a normal (<=100%) coupon,
    # but a percent coupon has no upper-bound validation today (a
    # separate, lower-severity finding) — never let a pathological
    # >100% coupon's discount exceed the line and refund a negative
    # amount through the gateway or wallet.
    refund_amount = max(refund_amount, Decimal("0"))

    # KNOWN GAP (flagged, not fixed, by F57): this line total has no
    # awareness of order.wallet_amount_used (F57 — wallet redeemed at
    # checkout). If part of *this order* was paid with wallet balance
    # rather than gateway/COD cash, a gateway/COD refund here can refund
    # more than was ever actually collected for this line, the same
    # class of bug the coupon-discount subtraction above already closed
    # for coupons specifically. wallet_amount_used is an order-level
    # amount with no per-line apportionment today (unlike coupon
    # discount, which apportion_discount_by_scope already snapshots per
    # line) — closing this properly needs the same kind of per-line
    # snapshot wallet redemption doesn't have yet. Deferred rather than
    # guessed at here.
    if effective_refund_type == RefundType.GATEWAY_REFUND:
        # A pentest pass found this only ever accepted PaymentStatus.PAID
        # — the *first* return on a multi-item prepaid order refunds
        # fine and flips the payment to PARTIALLY_REFUNDED (below), but
        # every *subsequent* item's return then hit this check and got
        # rejected outright, pushing staff into giving store credit for
        # money the shopper actually paid by card/UPI. A partial refund
        # is still a captured, refundable payment.
        if (
            payment is None
            or payment.status not in (PaymentStatus.PAID, PaymentStatus.PARTIALLY_REFUNDED)
            or not payment.razorpay_payment_id
        ):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This order has no captured gateway payment to refund")

        gateway.refund_payment(payment_id=payment.razorpay_payment_id, amount_rupees=float(refund_amount))

        # Whether every item on the order has now been refunded decides
        # Payment.status (full vs. partial) — a monetary comparison
        # against order.total would need to allocate discount and GST
        # per line, which neither source document specifies.
        already_refunded_item_ids = {
            r.order_item_id
            for r in db.execute(
                select(Return).where(Return.order_id == ret.order_id, Return.status == ReturnStatus.REFUNDED)
            ).scalars().all()
        }
        all_refunded = (already_refunded_item_ids | {ret.order_item_id}) >= {item.id for item in order.items}
        payment.status = PaymentStatus.REFUNDED if all_refunded else PaymentStatus.PARTIALLY_REFUNDED
    else:
        # STORE_CREDIT — completes the path WP12 left open: WP13 adds the
        # wallet_ledger table and the crediting step itself
        # (wallet/service.py::post_wallet_entry, the same function the
        # admin manual-adjust endpoint uses, so the denormalised
        # customers.wallet_balance can't drift between the two paths).
        if order.customer_id:
            post_wallet_entry(
                db, customer_id=order.customer_id, entry_type=WalletTransactionType.CREDIT,
                amount=refund_amount, reason=f"Return credit — order {order.id}", staff_id=staff_id,
                order_id=order.id,
            )

    ret.status = ReturnStatus.REFUNDED
    ret.refund_type = effective_refund_type
    ret.resolution_note = note
    ret.resolved_at = utcnow()
    db.flush()
    return ret, refund_amount


def notify_refund_processed(db: Session, order: Order, amount: Decimal) -> None:
    """Module 4.5's "refund processed" notification — call only after the
    resolving transaction has committed. Module 4.6 (WP19): also emails
    the customer when they have an address on file, same as
    orders/notifications.py::notify_order_status."""
    if not order.customer_id:
        return
    customer = db.get(Customer, order.customer_id)
    if customer is None:
        return
    send_whatsapp_template.delay(
        to=customer.phone, template_name="refund_processed",
        params={"order_id": order.id, "amount": str(amount)},
        customer_id=customer.id, order_id=order.id,
    )
    if customer.email:
        settings_row = get_or_create_settings(db)
        send_email_template.delay(
            to=customer.email,
            template_name="refund_processed",
            context={
                "order_id": order.id,
                "customer_name": customer.name or "Customer",
                "amount": float(amount),
                "business_name": settings_row.business_name or "The Store",
            },
            customer_id=customer.id,
            order_id=order.id,
        )
