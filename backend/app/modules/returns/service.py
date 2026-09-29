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

from app.core.logging import get_logger
from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderItem, OrderStatus
from app.modules.orders.service import transition_order_status
from app.modules.payments.gateway import PaymentGateway
from app.modules.payments.models import Payment, PaymentStatus, PaymentType
from app.modules.products.models import ProductVariant
from app.modules.returns.models import RefundType, Return, ReturnReason, ReturnStatus
from app.modules.settings.service import get_or_create_settings
from app.modules.wallet.models import WalletTransactionType
from app.modules.wallet.service import post_wallet_entry
from app.tasks.notification_tasks import send_email_template, send_whatsapp_template

# Every status a return can be in before it's "done" one way or another —
# used by REV-2's duplicate-request guard.
_ACTIVE_RETURN_STATUSES = (ReturnStatus.REQUESTED, ReturnStatus.APPROVED, ReturnStatus.REFUNDED)

# A pentest pass found _restock_returned_item ran unconditionally for
# every approved return, regardless of `reason` — a DAMAGED or
# QUALITY_ISSUE return put the defective item itself back into sellable
# stock for the next shopper to receive, and a WRONG_ITEM return restocked
# the item the customer actually *ordered* (which never left the shop, so
# its stock was never wrong in the first place) while the item genuinely
# shipped to them stayed a unit short with no correction at all. Only a
# reason where the item itself is presumed still sellable — the customer
# simply didn't want it — restocks; anything implying the item may be
# faulty, wrong, or otherwise unfit for resale does not, and staff must
# inspect it and use the ordinary adjust-stock endpoint to add it back
# once they've actually confirmed it's fine.
_RESTOCKABLE_RETURN_REASONS = (ReturnReason.SIZE_FIT, ReturnReason.CHANGED_MIND)

logger = get_logger(__name__)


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


def line_refund_amount(order: Order, item: OrderItem) -> Decimal:
    """What this specific line is actually owed back: pre-discount list
    price, minus this line's own snapshotted share of the order's coupon
    discount (OrderItem.discount_amount — see its own comment), plus this
    line's proportional share of the order's GST. A pentest pass found
    the discount subtraction already existed here but GST didn't — no
    per-line tax snapshot exists (unlike the discount, which
    apportion_discount_by_scope already writes per line at placement), so
    it's apportioned the same way: by this line's own share of the
    order's taxable subtotal (`order.subtotal - order.discount`, the same
    base orders/service.py::place_order computed the order's own tax
    against). A shopper who paid Rs 1,050 (Rs 1,000 + 5% GST) on a return
    got only the pre-tax Rs 1,000 back under the old code.

    Floored at 0 — a pathological >100% coupon (no upper-bound validation
    today, a separate lower-severity finding) must never refund a
    negative amount through the gateway or wallet.
    """
    taxable = Decimal(str(item.price_at_purchase)) * item.quantity - Decimal(str(item.discount_amount))
    taxable = max(taxable, Decimal("0"))
    order_taxable = Decimal(str(order.subtotal)) - Decimal(str(order.discount))
    order_tax = Decimal(str(order.cgst_amount)) + Decimal(str(order.sgst_amount)) + Decimal(str(order.igst_amount))
    tax_share = (taxable / order_taxable * order_tax) if order_taxable > 0 else Decimal("0")
    return taxable + tax_share


def _restock_returned_item(db: Session, item: OrderItem) -> str | None:
    """A pentest pass found an approved return never put the item back
    into sellable stock — `_deduct_stock_or_raise` (orders/service.py)
    decremented it at placement, and nothing on the return path ever
    reversed that, permanently shrinking inventory on every genuine
    return. Same row-locked, restock-alert-on-crossing pattern as
    orders/service.py::_restock_cancelled_order.

    A later pentest pass (F69) found this fired the alert itself, before
    resolve_return's own caller commits — a rollback after this point
    (its docstring's own "does not commit" contract) meant a shopper got
    told about a restock that was never actually saved. Returns the
    crossed variant's id instead of notifying directly, for the caller to
    act on only after its own commit — see returns/router.py."""
    variant = db.execute(
        select(ProductVariant).where(ProductVariant.id == item.variant_id).with_for_update()
    ).scalar_one_or_none()
    if variant is None:
        return None
    stock_before = variant.stock_qty
    variant.stock_qty += item.quantity
    if stock_before == 0 and variant.stock_qty > 0:
        return variant.id
    return None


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
    """Does not commit for a rejection or a pure store-credit approval —
    the caller (returns/router.py) commits those alongside its own
    audit_log row (RBAC-3 pattern: mutation and audit commit or roll
    back together).

    A real gateway refund is different: once `gateway.refund_payment`
    succeeds, real money has irreversibly left the store's account at
    Razorpay — a pentest pass found this function's own status change
    relied on the *caller's* later commit to become durable, so a
    failure anywhere after the gateway call (the audit-log write, a
    dropped connection) rolled the return back to REQUESTED with the
    refund already sent. A retry then re-ran this function, saw
    REQUESTED again, and sent a second real refund for the same return.
    So the gateway-refund path below commits *itself*, immediately after
    recording the gateway's own refund id — before doing anything else
    (restock, the order-level RETURNED check) — so a later failure can
    at worst leave bookkeeping to redo, never send a duplicate payout.
    Every other path keeps the original "caller commits" contract.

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
    if order is None or order_item is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Return references a missing order or item")
    payment = db.execute(select(Payment).where(Payment.order_id == ret.order_id)).scalar_one_or_none()

    # REV-3 default, overridable by staff (e.g. a COD order the owner
    # wants refunded by hand outside the gateway is still store_credit
    # here — v1 has no manual-cash-refund status distinct from credit).
    requested_channel = refund_type or (
        RefundType.GATEWAY_REFUND
        if payment and payment.payment_type == PaymentType.PREPAID_FULL
        else RefundType.STORE_CREDIT
    )

    refund_amount = line_refund_amount(order, order_item)

    gateway_portion = Decimal("0")
    gateway_refund_id: str | None = None
    if requested_channel == RefundType.GATEWAY_REFUND:
        gateway_captured = (
            payment is not None
            and bool(payment.razorpay_payment_id)
            and payment.status in (PaymentStatus.PAID, PaymentStatus.PARTIALLY_REFUNDED)
        )
        # F57 — wallet balance redeemed at checkout means part (or all)
        # of this order's `total` was never gateway money to begin with.
        # A pentest pass found a fully wallet-covered prepaid order
        # (payment.amount == 0, never captured by the gateway at all)
        # unconditionally hit the "no captured gateway payment" error
        # below, forcing staff to notice and manually switch to store
        # credit for what is actually a completely ordinary refund; and
        # a *partly* wallet-covered order asked the gateway to refund
        # more than it had ever actually captured, which Razorpay
        # rejects — surfacing as a generic "gateway unreachable" 502
        # that retrying can never fix. Both are closed the same way:
        # cap what's asked of the gateway at what it can actually give
        # back, and send the rest — the customer's own wallet money —
        # back to their wallet instead, in the same resolution, rather
        # than erroring or silently over-refunding.
        order_wallet_covered = Decimal(str(order.wallet_amount_used)) > 0
        if not gateway_captured and not order_wallet_covered:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This order has no captured gateway payment to refund")

        if gateway_captured:
            assert payment is not None
            # A pentest pass found this only ever accepted a fresh PAID
            # payment — the *first* return on a multi-item prepaid order
            # refunded fine, but every *subsequent* item's return then
            # asked for the item's own full amount again with nothing
            # tracking how much of the captured payment was already
            # given back, silently over-refunding past what was ever
            # paid. `gateway_refunded_so_far` re-derives that from the
            # return rows themselves (this table carries no amount
            # column, by design — see its own models.py docstring).
            #
            # KNOWN SIMPLIFICATION: this recomputes each prior item's
            # *full* line amount, not just whatever share of it actually
            # went through the gateway — for an order that mixes wallet
            # coverage with more than one gateway-refunded return, this
            # can slightly over-count what's "already gateway-refunded"
            # and route a little more of a later item to wallet credit
            # than strictly necessary. Never over-refunds and never
            # shortchanges the customer (the shortfall always still goes
            # to their wallet, just via a different channel than ideal)
            # — a real gap only in a three-way-narrow case (F57 wallet
            # coverage + multiple items + multiple separate resolutions),
            # not fixed here to avoid adding a second amount column to a
            # table deliberately kept amount-free.
            prior_gateway_items = db.execute(
                select(OrderItem)
                .join(Return, Return.order_item_id == OrderItem.id)
                .where(
                    Return.order_id == ret.order_id,
                    Return.status == ReturnStatus.REFUNDED,
                    Return.refund_type == RefundType.GATEWAY_REFUND,
                )
            ).scalars().all()
            gateway_refunded_so_far = sum(
                (line_refund_amount(order, item) for item in prior_gateway_items), Decimal("0")
            )
            gateway_available = Decimal(str(payment.amount)) - gateway_refunded_so_far
            gateway_portion = min(refund_amount, max(gateway_available, Decimal("0")))

        wallet_portion = refund_amount - gateway_portion
        if gateway_portion > 0:
            assert payment is not None and payment.razorpay_payment_id is not None
            result = gateway.refund_payment(payment_id=payment.razorpay_payment_id, amount_rupees=float(gateway_portion))
            gateway_refund_id = result.gateway_refund_id
        if wallet_portion > 0 and order.customer_id:
            post_wallet_entry(
                db, customer_id=order.customer_id, entry_type=WalletTransactionType.CREDIT,
                amount=wallet_portion, reason=f"Return credit (wallet-paid portion) — order {order.id}",
                staff_id=staff_id, order_id=order.id,
            )

        # Whether every item ever actually refunded *through the
        # gateway* now covers the whole order decides Payment.status —
        # an item resolved via pure store credit never touched this
        # captured payment at all, so it must never count toward "the
        # gateway payment is now fully refunded" (a pentest pass found
        # this previously counted any REFUNDED return regardless of
        # channel, marking a payment REFUNDED while most of it was still
        # sitting captured, un-refunded, at Razorpay).
        effective_refund_type = RefundType.GATEWAY_REFUND if gateway_portion > 0 else RefundType.STORE_CREDIT
        if payment is not None and payment.razorpay_payment_id:
            already_gateway_refunded_ids = {item.id for item in prior_gateway_items} if gateway_captured else set()
            if effective_refund_type == RefundType.GATEWAY_REFUND:
                already_gateway_refunded_ids.add(ret.order_item_id)
            if already_gateway_refunded_ids:
                all_gateway_refunded = already_gateway_refunded_ids >= {item.id for item in order.items}
                payment.status = PaymentStatus.REFUNDED if all_gateway_refunded else PaymentStatus.PARTIALLY_REFUNDED
    else:
        # STORE_CREDIT — completes the path WP12 left open: WP13 adds the
        # wallet_ledger table and the crediting step itself
        # (wallet/service.py::post_wallet_entry, the same function the
        # admin manual-adjust endpoint uses, so the denormalised
        # customers.wallet_balance can't drift between the two paths).
        effective_refund_type = RefundType.STORE_CREDIT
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
    ret.gateway_refund_id = gateway_refund_id
    db.flush()

    if gateway_portion > 0:
        # See this function's own docstring: durable now, before doing
        # anything else, so a later failure can never turn into a
        # second real payout on retry.
        db.commit()

    # Not a real column — see _restock_returned_item's own comment on why
    # this is stashed on `ret` for the caller to notify about only after
    # its own commit, rather than fired from in here. See
    # _RESTOCKABLE_RETURN_REASONS's own comment on why this only runs for
    # a subset of reasons.
    if ret.reason in _RESTOCKABLE_RETURN_REASONS:
        ret._pending_restock_variant_id = _restock_returned_item(db, order_item)

    # A pentest pass found a fully-returned order stayed DELIVERED
    # forever — nothing ever moved it to the terminal RETURNED status
    # the state machine already defines. Only flips once *every* item on
    # the order has itself been refunded; a partially-returned order
    # (some items kept) correctly stays DELIVERED.
    all_items_refunded = {
        r.order_item_id
        for r in db.execute(
            select(Return).where(Return.order_id == order.id, Return.status == ReturnStatus.REFUNDED)
        ).scalars().all()
    } >= {item.id for item in order.items}
    if all_items_refunded and order.status == OrderStatus.DELIVERED:
        transition_order_status(db, order, OrderStatus.RETURNED, staff_id=staff_id, note="All items returned")

    return ret, refund_amount


def notify_refund_processed(db: Session, order: Order, amount: Decimal) -> None:
    """Module 4.5's "refund processed" notification — call only after the
    resolving transaction has committed. Module 4.6 (WP19): also emails
    the customer when they have an address on file, same as
    orders/notifications.py::notify_order_status.

    A pentest pass found neither `.delay()` call here was guarded: a
    broker outage raised straight out of this function into a caller
    (returns/router.py) for whom the refund itself was already committed
    and, for a gateway refund, already irreversibly sent — surfacing as a
    500 for a request that had, in every way that matters, already
    succeeded. Each channel is now independently guarded, same as
    orders/notifications.py::notify_order_status already does for the
    identical reason."""
    if not order.customer_id:
        return
    customer = db.get(Customer, order.customer_id)
    if customer is None:
        return
    try:
        send_whatsapp_template.delay(
            to=customer.phone, template_name="refund_processed",
            params={"order_id": order.id, "amount": str(amount)},
            customer_id=customer.id, order_id=order.id,
        )
    except Exception:
        logger.exception("refund_whatsapp_notify_queue_failed", extra={"order_id": order.id})
    if customer.email:
        settings_row = get_or_create_settings(db)
        try:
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
        except Exception:
            logger.exception("refund_email_notify_queue_failed", extra={"order_id": order.id})
