"""Order placement, state machine, and self-service cancellation.

Ref: Master Plan WP06-T30/T31/T35 — IDM-1 (atomic placement), COD-1/COD-2
(eligibility gate), ORD-1 (illegal transition -> 409), ORD-4 (every change
logged).
"""
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.rate_limit import bump_and_check
from app.core.time import utcnow
from app.modules.cart.checkout_schemas import InlineAddressIn
from app.modules.cart.models import Cart
from app.modules.cart.service import get_cart_detail
from app.modules.coupons.service import (
    ScopedCartLine,
    apportion_discount_by_scope,
    redeem_coupon,
    release_coupon_for_order,
)
from app.modules.customers.models import Address, Customer
from app.modules.customers.service import get_or_create_guest_customer
from app.modules.logistics.service import create_remittance_for_order, void_pending_remittance
from app.modules.orders.models import Order, OrderItem, OrderSource, OrderStatus, OrderStatusLog
from app.modules.orders.notifications import notify_order_status
from app.modules.orders.schemas import ManualOrderCreateIn, PlaceOrderIn
from app.modules.payments.gateway import PaymentGateway
from app.modules.payments.models import Payment, PaymentStatus, PaymentType
from app.modules.products.models import Product, ProductVariant
from app.modules.products.stock import maybe_alert_low_stock
from app.modules.settings.service import check_serviceability, get_or_create_settings
from app.modules.settings.tax import compute_tax
from app.modules.wallet.models import WalletTransactionType
from app.modules.wallet.service import post_wallet_entry
from app.modules.wishlist.service import notify_restock_alerts

logger = get_logger(__name__)

# ORD-1 — the allowed-transition graph. Anything not listed here for a
# given "from" status is illegal and returns 409, including staying put or
# skipping a step (Placed -> Shipped, say).
_ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PLACED: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PACKED, OrderStatus.CANCELLED},
    OrderStatus.PACKED: {OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: {OrderStatus.OUT_FOR_DELIVERY},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: {OrderStatus.RETURNED},
    OrderStatus.CANCELLED: set(),
    OrderStatus.RETURNED: set(),
}

# The sequence self-service cancellation's cutoff is measured against
# (Module 4.3) — everything from `cancellation_cutoff_status` onward is
# too late for the shopper to cancel themselves.
_FORWARD_SEQUENCE = [
    OrderStatus.PLACED,
    OrderStatus.CONFIRMED,
    OrderStatus.PACKED,
    OrderStatus.SHIPPED,
    OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.DELIVERED,
]


def _restock_cancelled_order(db: Session, order: Order) -> list[str]:
    """A pentest pass found that cancelling an order never returned its
    stock to inventory — `_deduct_stock_or_raise` (below) decremented
    every line at placement, and the only other path that ever
    increases `stock_qty` is staff's manual `adjust_stock`. Combined
    with COD-token-advance orders sitting at PLACED with nothing
    captured, a place-then-cancel loop cost a shopper nothing while
    permanently erasing real inventory. `transition_order_status`'s own
    graph (`CANCELLED` has no outgoing edges) guarantees this only ever
    runs once per order. Row-locked the same way placement's own
    deduction is, so a restock racing a concurrent purchase can't lose
    an update.

    A later pentest pass (wishlist module) found this restock never
    told anyone: `products/stock.py::adjust_stock` — the only *other*
    path that increases `stock_qty` — fires `notify_restock_alerts` on
    a 0 -> positive crossing, but a shopper waiting on the exact same
    variant coming back via a cancellation never heard about it. Same
    crossing check, same call, here too.

    A still later pentest pass (audit module, F69) found this fired the
    alert itself, before `transition_order_status`'s own caller commits
    — a rollback after this point meant a shopper got told about a
    restock that was never actually saved. Returns the crossed variant
    ids instead, for the caller to notify only after its own commit —
    see self_service_cancel/orders-router's admin_update_status.
    """
    restocked_variant_ids: list[str] = []
    items = db.execute(select(OrderItem).where(OrderItem.order_id == order.id)).scalars().all()
    for item in items:
        variant = db.execute(
            select(ProductVariant).where(ProductVariant.id == item.variant_id).with_for_update()
        ).scalar_one_or_none()
        if variant is None:
            continue
        stock_before = variant.stock_qty
        variant.stock_qty += item.quantity
        if stock_before == 0 and variant.stock_qty > 0:
            restocked_variant_ids.append(variant.id)
    db.flush()
    return restocked_variant_ids


def _assert_transition_allowed(order: Order, new_status: OrderStatus) -> None:
    allowed = _ALLOWED_TRANSITIONS.get(order.status, set())
    if new_status not in allowed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Cannot move an order from '{order.status.value}' to '{new_status.value}'",
        )


def refund_captured_payment_on_cancel(
    db: Session, order: Order, *, gateway: PaymentGateway | None
) -> tuple[Decimal, str] | None:
    """A pentest pass found cancelling a *paid* order restocked it and
    cancelled it but never gave the captured money back: a prepaid order
    (or a COD order's token advance) that had already been paid through
    the gateway was simply kept by the store. `self_service_cancel` lets a
    shopper cancel a CONFIRMED order until the configured cutoff, and
    staff can cancel through the admin status route — neither touched the
    gateway.

    Refunds the captured amount back to the original payment method, and
    must be called *before* `transition_order_status(..., CANCELLED)`:

    - The transition is validated first, so an illegal cancel (409) never
      sends a refund for an order that stays open.
    - The gateway call happens with nothing else pending. If the gateway
      is unreachable it raises (502) and the order is left untouched, so
      the customer can simply retry — never a cancelled order with the
      money still held.
    - Once the gateway succeeds, real money has left the store's account.
      Like returns/service.py::resolve_return, this commits *itself*
      immediately, marking the payment REFUNDED, so a failure later in the
      cancel (an audit-log write, a dropped connection) can never lead a
      retry to send a second refund: the retry sees REFUNDED and skips
      straight to cancelling.

    The Payment row is locked and re-read (`populate_existing`) so two
    concurrent cancels of the same order can't both refund. Returns
    (amount, gateway refund id) when a refund was sent, else None (nothing
    captured: an unpaid prepaid order, a plain COD order, or an order fully
    covered by wallet balance — that portion is returned by
    `_release_order_holds`). Stashes the same tuple on the order as
    `_gateway_refund` so the cancellation's status-log note can record it
    and the caller can send the refund notification after its own commit.
    """
    _assert_transition_allowed(order, OrderStatus.CANCELLED)
    payment = db.execute(
        select(Payment).where(Payment.order_id == order.id).with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if payment is None or payment.status != PaymentStatus.PAID or not payment.razorpay_payment_id:
        return None
    amount = Decimal(str(payment.amount))
    if amount <= 0:
        return None
    if gateway is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "This order has a captured payment that must be refunded, but the payment gateway is unavailable.",
        )
    result = gateway.refund_payment(payment_id=payment.razorpay_payment_id, amount_rupees=float(amount))
    payment.status = PaymentStatus.REFUNDED
    db.commit()
    logger.info(
        "order_cancel_payment_refunded",
        extra={"order_id": order.id, "amount": str(amount), "gateway_refund_id": result.gateway_refund_id},
    )
    refund = (amount, result.gateway_refund_id)
    order._gateway_refund = refund
    return refund


def _release_order_holds(db: Session, order: Order, *, staff_id: str | None) -> None:
    """A pentest pass found cancelling an order gave back its stock but not
    the two other things placement took from the customer: the wallet
    balance redeemed at checkout (a customer who redeemed ₹200 and then
    cancelled an unpaid order simply lost the ₹200) and the coupon
    redemption (a `usage_limit=1` coupon stayed burned forever by an order
    that never completed). Both are given back here, in the same
    transaction as the status change. `transition_order_status`'s graph
    (CANCELLED has no outgoing edges) guarantees this runs at most once per
    order, so the credit can never be applied twice.

    Only the wallet portion is returned here. A payment already captured by
    the gateway is a separate refund flow (see returns/service.py) and is
    deliberately not touched by this helper."""
    wallet_used = Decimal(str(order.wallet_amount_used or 0))
    if wallet_used > 0 and order.customer_id:
        post_wallet_entry(
            db, customer_id=order.customer_id, entry_type=WalletTransactionType.CREDIT,
            amount=wallet_used, reason=f"Refund of wallet balance — order {order.id} cancelled",
            staff_id=staff_id, order_id=order.id,
        )
    release_coupon_for_order(db, order.id)


def transition_order_status(
    db: Session, order: Order, new_status: OrderStatus, *, staff_id: str | None = None, note: str | None = None
) -> Order:
    """ORD-1/ORD-4. Does not commit — caller decides the transaction
    boundary (order placement commits its own initial log entry; admin
    updates in WP08 commit theirs alongside the audit_log row).

    On a transition to CANCELLED, stashes any restocked variant ids that
    crossed 0 -> positive as a plain (non-persisted) `order` attribute,
    `_pending_restock_variant_ids` — not a real column, just a way to
    hand the caller what to notify about after its own commit, without
    changing this function's return type for the several callers that
    transition to other statuses and have nothing to do with it."""
    _assert_transition_allowed(order, new_status)
    if new_status == OrderStatus.CANCELLED:
        order._pending_restock_variant_ids = _restock_cancelled_order(db, order)
        # A pentest pass found a cancelled order's COD remittance row
        # (if one existed and nothing had been collected on it yet) was
        # simply left at PENDING forever — the reconciliation screen had
        # no way to tell "still waiting on the courier" from "this order
        # was cancelled, there's nothing to collect." A remittance
        # already COLLECTED/DISCREPANCY/REMITTED is left alone: once cash
        # has actually changed hands, that history stays real regardless
        # of what happens to the order afterward.
        void_pending_remittance(db, order)
        _release_order_holds(db, order, staff_id=staff_id)
    if new_status == OrderStatus.CANCELLED:
        refund = getattr(order, "_gateway_refund", None)
        if refund is not None:
            refund_note = f"Payment of ₹{refund[0]} refunded to the original payment method (refund {refund[1]})"
            note = f"{note}. {refund_note}" if note else refund_note
    order.status = new_status
    db.add(OrderStatusLog(order_id=order.id, status=new_status, note=note, changed_by_staff_id=staff_id))
    db.flush()
    return order


def assign_courier(
    db: Session, order: Order, *, courier_partner: str, tracking_number: str | None, awb_number: str | None
) -> Order:
    """Module 10.4 — recorded manually by staff (a local delivery boy or
    a 3PL like Delhivery/ST Courier/India Post), on the same
    courier_partner/tracking_number/awb_number columns a future automated
    3PL integration could populate without a schema change. Does not
    commit — the caller pairs this with its own audit_log row.

    A pentest pass found this had no status check at all — a courier
    could be (re)assigned to an order that's already CANCELLED, with
    nothing left to ship. Same "don't let staff mutate a cancelled
    order's fulfillment data" reasoning as
    logistics/service.py::mark_collected's own cancelled check.
    """
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot assign a courier to a cancelled order")
    order.courier_partner = courier_partner
    order.tracking_number = tracking_number
    order.awb_number = awb_number
    db.flush()
    return order


def _resolve_or_create_address(
    db: Session, *, customer_id: str, address_id: str | None, address: InlineAddressIn | None
) -> Address:
    """Shared by place_order (online checkout) and create_manual_order
    (WP14, staff-keyed phone orders) — takes the two fields directly
    rather than a whole payload object so it isn't coupled to either
    caller's own request schema."""
    if address_id:
        resolved = db.get(Address, address_id)
        if resolved is None or resolved.customer_id != customer_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Address not found")
        return resolved
    if address:
        # An address typed at checkout is saved to the customer's book. It was
        # labelled "Checkout", which then showed in their Addresses page as if
        # it were a place; "Home" is the same default the address form uses,
        # and the first address someone saves becomes their default.
        has_addresses = db.scalar(select(func.count()).select_from(Address).where(Address.customer_id == customer_id))
        resolved = Address(
            customer_id=customer_id,
            label="Home",
            line1=address.line1,
            line2=address.line2,
            landmark=address.landmark,
            city=address.city,
            state=address.state,
            pincode=address.pincode,
            is_default=not has_addresses,
        )
        db.add(resolved)
        db.flush()
        return resolved
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide either address_id or an inline address")


def _check_cod_eligibility(db: Session, *, pincode: str, total: Decimal) -> None:
    """COD-1 (order-value cap) / COD-2 (per-pincode disable). Blocked COD
    guides the shopper to prepaid rather than a dead end.

    A pentest pass found this only ever enforced the store-wide
    `cod_max_order_value` — a pincode's own, tighter
    `cod_max_order_value_override` (settings/models.py::ServiceablePincode,
    meant for e.g. a remote taluk with a lower local COD risk appetite)
    was silently never checked, so a ₹1,050 COD order sailed through on a
    pincode configured with a ₹100 local cap. The effective cap is the
    pincode's own override when one is set, falling back to the
    store-wide value only when it isn't — never the looser of the two.
    """
    settings_row = get_or_create_settings(db)
    serviceability = check_serviceability(db, pincode)
    if not serviceability.cod_enabled:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Cash on Delivery isn't available for this pincode. Please choose prepaid payment instead.",
        )
    effective_max = (
        serviceability.cod_max_order_value_override
        if serviceability.cod_max_order_value_override is not None
        else settings_row.cod_max_order_value
    )
    if effective_max is not None and total > Decimal(str(effective_max)):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Cash on Delivery is only available for orders up to ₹{effective_max}. "
            "Please choose prepaid payment instead.",
        )


def _deduct_stock_or_raise(db: Session, variant_id: str, quantity: int) -> ProductVariant:
    # `with_for_update()` locks the row on PostgreSQL so two orders racing
    # for the last units of stock can't both succeed; a correct no-op on
    # SQLite's single-writer model (what the test suite runs against).
    # Message text stays checkout-neutral ("this item", not "your cart")
    # since WP14's create_manual_order shares this helper too.
    variant = db.execute(
        select(ProductVariant).where(ProductVariant.id == variant_id).with_for_update()
    ).scalar_one_or_none()
    # A pentest pass found a cart line survived a product being withdrawn
    # after it was added (cart itself has no active-product check at read
    # time — only at add time, see cart/service.py::_get_variant_or_404's
    # own comment) and could still be checked out: `variant.is_active`
    # alone doesn't cover the product being pulled from sale.
    product = db.get(Product, variant.product_id) if variant is not None else None
    if variant is None or not variant.is_active or product is None or not product.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "One of the selected items is no longer available")
    if variant.stock_qty < quantity:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Only {variant.stock_qty} left in stock for one of the selected items",
        )
    variant.stock_qty -= quantity
    db.flush()
    return variant


# A pentest pass found placing an order had no rate limit at all — unlike
# OTP request or the contact form, both of which have one for the same
# reason: this endpoint needs only a phone number, no auth, and stock is
# deducted at placement (see _deduct_stock_or_raise above). Combined with
# an unpaid prepaid order never releasing its hold on stock until
# expire_stale_placed_orders below runs, an attacker could otherwise place
# unlimited hoarding orders in a tight loop faster than the expiry job
# could ever catch up. Same phone+IP pairing cms/service.py's own contact-
# form rate limit already uses, for the identical "the phone is entirely
# caller-supplied" reasoning — bump_and_check is the same already-fixed
# atomic primitive.
_ORDER_PLACEMENT_RATE_PREFIX = "order_place_rate:"
_ORDER_PLACEMENT_IP_RATE_PREFIX = "order_place_rate_ip:"
_ORDER_PLACEMENT_MAX_PER_PHONE_PER_WINDOW = 5
_ORDER_PLACEMENT_MAX_PER_IP_PER_WINDOW = 15
_ORDER_PLACEMENT_RATE_LIMIT_WINDOW_SECONDS = 3600  # 1 hour


def _check_and_bump_order_placement_rate_limit(phone: str, ip: str | None) -> None:
    count = bump_and_check(
        _ORDER_PLACEMENT_RATE_PREFIX, phone, window_seconds=_ORDER_PLACEMENT_RATE_LIMIT_WINDOW_SECONDS
    )
    if count > _ORDER_PLACEMENT_MAX_PER_PHONE_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many orders placed. Please try again later.")
    if ip:
        ip_count = bump_and_check(
            _ORDER_PLACEMENT_IP_RATE_PREFIX, ip, window_seconds=_ORDER_PLACEMENT_RATE_LIMIT_WINDOW_SECONDS
        )
        if ip_count > _ORDER_PLACEMENT_MAX_PER_IP_PER_WINDOW:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "Too many orders placed from this network. Please try again later."
            )


def place_order(
    db: Session, *, cart: Cart, customer: Customer | None, payload: PlaceOrderIn, client_ip: str | None = None
) -> Order:
    """IDM-1 — stock, coupon, and the order itself commit atomically:
    every write below happens on `db` without an intermediate commit, so a
    single `db.commit()` at the end (or the exception path's implicit
    rollback) is the only thing that ever actually persists any of it.
    """
    if customer is None:
        if not payload.guest_phone:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "guest_phone is required for guest checkout")
        customer = get_or_create_guest_customer(db, phone=payload.guest_phone)
    # Rate-limited on `customer.phone`, not the caller's raw
    # `payload.guest_phone` — get_or_create_guest_customer above already
    # normalized it (same E.164 canonicalization OTP request uses), so a
    # stray-space/no-country-code variant can't mint itself a fresh
    # rate-limit budget the way the pre-F69 OTP bug once let it.
    # Fail *open* on a Redis outage, unlike the login/OTP limiters: this is
    # abuse mitigation on the revenue path, and refusing every order because
    # a counter store is down costs far more than the few hoarding orders an
    # outage window could let through (the expiry job still releases them).
    try:
        _check_and_bump_order_placement_rate_limit(customer.phone, client_ip)
    except RedisError:
        logger.warning("order_placement_rate_limit_unavailable")

    address = _resolve_or_create_address(
        db, customer_id=customer.id, address_id=payload.address_id, address=payload.address
    )

    serviceability = check_serviceability(db, address.pincode)
    if not serviceability.serviceable:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, serviceability.message or "This pincode is not serviceable")

    cart_detail = get_cart_detail(db, cart, customer_id=customer.id)
    if not cart_detail.items:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cart is empty")
    if cart_detail.has_stock_warnings:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Some items in your cart are no longer available in the requested quantity")
    if cart.coupon_code and cart_detail.coupon_invalid_reason:
        # An applied coupon that went stale between the last checkout quote
        # and now (someone else just exhausted it, it expired mid-checkout,
        # ...) fails placement outright with the specific reason (Module
        # 2.8) rather than silently dropping the discount and charging the
        # shopper full price without telling them.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, cart_detail.coupon_invalid_reason)

    settings_row = get_or_create_settings(db)
    taxable_amount = Decimal(str(cart_detail.subtotal)) - Decimal(str(cart_detail.coupon_discount))
    if taxable_amount < 0:
        taxable_amount = Decimal("0")
    tax = compute_tax(
        taxable_amount=taxable_amount,
        home_state=settings_row.home_state,
        shipping_state=address.state,
        rate_percent=settings_row.default_tax_rate_percent,
    )
    total = taxable_amount + tax.total_tax

    if payload.delivery_method == "cod":
        _check_cod_eligibility(db, pincode=address.pincode, total=total)
        payment_type = (
            PaymentType.COD_TOKEN_ADVANCE if settings_row.cod_token_advance_enabled else PaymentType.COD
        )
    else:
        payment_type = PaymentType.PREPAID_FULL

    order = Order(
        customer_id=customer.id,
        guest_phone=customer.phone if customer.is_guest else None,
        address_id=address.id,
        status=OrderStatus.PLACED,
        subtotal=cart_detail.subtotal,
        discount=cart_detail.coupon_discount,
        cgst_amount=tax.cgst_amount,
        sgst_amount=tax.sgst_amount,
        igst_amount=tax.igst_amount,
        tax_type=tax.tax_type,
        total=total,
        coupon_code=cart_detail.coupon_code if cart_detail.coupon_discount else None,
        source=OrderSource.ONLINE,
    )
    db.add(order)
    db.flush()  # assigns order.id

    scoped_lines: list[ScopedCartLine] = []
    order_items: list[OrderItem] = []
    stock_before_by_variant: dict[str, int] = {}
    for item in cart.items:
        existing_variant = db.get(ProductVariant, item.variant_id)
        if existing_variant is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Cart variant is no longer available")
        stock_before_by_variant[item.variant_id] = existing_variant.stock_qty
        variant = _deduct_stock_or_raise(db, item.variant_id, item.quantity)
        product = db.get(Product, variant.product_id)
        if product is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Cart product is no longer available")
        order_items.append(
            OrderItem(
                order_id=order.id,
                variant_id=variant.id,
                quantity=item.quantity,
                price_at_purchase=variant.price,
            )
        )
        scoped_lines.append(
            ScopedCartLine(
                product_id=product.id, category_id=product.category_id,
                line_total=Decimal(str(variant.price)) * item.quantity,
            )
        )

    if order.coupon_code:
        # Raises (and so rolls back the stock deductions above too, since
        # nothing has committed yet) if the coupon became invalid between
        # the last cart read and now — e.g. someone else just exhausted it.
        redeem_coupon(
            db, code=order.coupon_code, customer_id=customer.id, order_id=order.id,
            cart_lines=scoped_lines, subtotal=Decimal(str(cart_detail.subtotal)),
        )
        # Snapshots each line's own share of the order-level discount
        # (see OrderItem.discount_amount's own comment) — a return
        # against this order reads it back rather than assuming the
        # line's full price_at_purchase was actually paid.
        line_discounts = apportion_discount_by_scope(
            db, code=order.coupon_code, cart_lines=scoped_lines,
            discount_total=Decimal(str(cart_detail.coupon_discount)),
        )
        for order_item, discount_share in zip(order_items, line_discounts, strict=False):
            order_item.discount_amount = discount_share

    for order_item in order_items:
        db.add(order_item)

    db.add(OrderStatusLog(order_id=order.id, status=OrderStatus.PLACED, changed_by_staff_id=None))

    # F57 — wallet redemption, debited in this same not-yet-committed
    # transaction so a later failure rolls it back with everything else.
    # Clamped to `total` only (never negative, never more than what's
    # owed) — the real balance check happens inside post_wallet_entry
    # itself, under a row lock, the same way a coupon that went stale
    # between quote and placement fails the whole order above rather
    # than silently charging a different amount: if the client's number
    # doesn't match the real balance, this raises 400 and nothing here
    # commits. staff_id=None — this is the customer spending their own
    # balance, not a staff-initiated adjustment.
    wallet_amount_used = Decimal("0")
    requested_wallet_amount = min(Decimal(str(payload.wallet_amount)), total)
    if requested_wallet_amount > 0:
        post_wallet_entry(
            db, customer_id=customer.id, entry_type=WalletTransactionType.DEBIT,
            amount=requested_wallet_amount, reason=f"Redeemed at checkout — order {order.id}",
            staff_id=None, order_id=order.id,
        )
        wallet_amount_used = requested_wallet_amount
    order.wallet_amount_used = float(wallet_amount_used)
    payable_total = total - wallet_amount_used
    # Wallet balance is the customer's own money, not a discount — it can
    # cover a COD or a prepaid order exactly the same way, so full
    # coverage skips the payment step regardless of which delivery_method
    # was chosen (see the transition below).
    fully_covered_by_wallet = payable_total <= 0

    if fully_covered_by_wallet:
        payment_amount = Decimal("0")
    elif payment_type == PaymentType.COD_TOKEN_ADVANCE:
        # Never ask to advance more than what's actually left to pay.
        payment_amount = min(Decimal(str(settings_row.cod_token_advance_amount)), payable_total)
    else:
        payment_amount = payable_total
    db.add(
        Payment(
            order_id=order.id, payment_type=payment_type, amount=payment_amount,
            # Fully wallet-covered means there's nothing left for a
            # gateway or courier to ever collect — mark it paid now
            # rather than leaving it PENDING forever with no collection
            # step left to resolve it.
            status=PaymentStatus.PAID if fully_covered_by_wallet else PaymentStatus.PENDING,
        )
    )

    if not fully_covered_by_wallet and payment_type in (PaymentType.COD, PaymentType.COD_TOKEN_ADVANCE):
        # Module 10.5 — every COD order gets a remittance row from day
        # one, in the same not-yet-committed transaction as the order
        # itself, so the reconciliation screen never has to distinguish
        # "not created yet" from "pending". Skipped when wallet already
        # covers the order in full — there's nothing left to collect or
        # remit.
        create_remittance_for_order(db, order)

    if fully_covered_by_wallet or payment_type == PaymentType.COD:
        # Module 3.2/Build Phasing — plain COD (no token advance) skips the
        # payment flow entirely and moves straight to Confirmed. F57
        # extends the same skip to any order wallet balance covers in
        # full, prepaid included — there's no payment left to wait for.
        transition_order_status(db, order, OrderStatus.CONFIRMED, staff_id=None)
        for item in list(cart.items):
            db.delete(item)
        cart.coupon_code = None

    db.commit()
    db.refresh(order)
    if order.status == OrderStatus.CONFIRMED:
        notify_order_status(db, order)  # only after commit — see notifications.py
    for variant_id, stock_before in stock_before_by_variant.items():
        current_variant = db.get(ProductVariant, variant_id)
        if current_variant is not None:
            current_product = db.get(Product, current_variant.product_id)
            if current_product is not None:
                maybe_alert_low_stock(db, current_variant, current_product, stock_before=stock_before)
    return order


def create_manual_order(
    db: Session, *, staff_id: str, payload: ManualOrderCreateIn
) -> tuple[Order, dict[str, int]]:
    """Module 11.2 — staff key in a phone/WhatsApp order on a customer's
    behalf; it follows the same status lifecycle and notification flow as
    a self-service online order (place_order above), just without a Cart
    object driving it. No coupon support here — the terse WP14 task list
    names only customer list/history and manual order creation, and a
    staff-applied coupon adds real surface (validation, per-line scoping)
    for a feature phone orders rarely use; a gap worth raising if it turns
    out to matter, not something to half-build.
    """
    customer = get_or_create_guest_customer(db, phone=payload.customer_phone, name=payload.customer_name)
    address = _resolve_or_create_address(
        db, customer_id=customer.id, address_id=payload.address_id, address=payload.address
    )

    serviceability = check_serviceability(db, address.pincode)
    if not serviceability.serviceable:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, serviceability.message or "This pincode is not serviceable")

    settings_row = get_or_create_settings(db)

    order = Order(
        customer_id=customer.id,
        guest_phone=customer.phone if customer.is_guest else None,
        address_id=address.id,
        status=OrderStatus.PLACED,
        subtotal=0,
        discount=0,
        cgst_amount=0,
        sgst_amount=0,
        igst_amount=0,
        tax_type="",
        total=0,
        created_by_staff_id=staff_id,
        source=OrderSource.STAFF_MANUAL,
    )
    db.add(order)
    db.flush()  # assigns order.id

    subtotal = Decimal("0")
    stock_before_by_variant: dict[str, int] = {}
    for item in payload.items:
        existing_variant = db.get(ProductVariant, item.variant_id)
        if existing_variant is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
        stock_before_by_variant[item.variant_id] = existing_variant.stock_qty
        variant = _deduct_stock_or_raise(db, item.variant_id, item.quantity)
        subtotal += Decimal(str(variant.price)) * item.quantity
        db.add(
            OrderItem(
                order_id=order.id, variant_id=variant.id, quantity=item.quantity, price_at_purchase=variant.price
            )
        )

    tax = compute_tax(
        taxable_amount=subtotal, home_state=settings_row.home_state,
        shipping_state=address.state, rate_percent=settings_row.default_tax_rate_percent,
    )
    total = subtotal + tax.total_tax
    order.subtotal = subtotal
    order.cgst_amount = tax.cgst_amount
    order.sgst_amount = tax.sgst_amount
    order.igst_amount = tax.igst_amount
    order.tax_type = tax.tax_type
    order.total = total

    if payload.delivery_method == "cod":
        _check_cod_eligibility(db, pincode=address.pincode, total=total)
        payment_type = (
            PaymentType.COD_TOKEN_ADVANCE if settings_row.cod_token_advance_enabled else PaymentType.COD
        )
    else:
        payment_type = PaymentType.PREPAID_FULL

    db.add(OrderStatusLog(order_id=order.id, status=OrderStatus.PLACED, changed_by_staff_id=staff_id))

    # A pentest pass found this used the raw advance setting unclamped,
    # unlike place_order's own `min(cod_token_advance_amount, payable_total)`
    # — a manual order smaller than the configured advance (e.g. a ₹30
    # order against a ₹50 advance setting) created a Payment for more
    # than the order actually owed. payments/service.py::create_payment_order
    # already refuses to quote a gateway payment above the order's payable
    # total, so that advance could never actually be paid — the order was
    # stuck. Manual orders have no wallet redemption, so `total` alone is
    # the full payable amount here (no `wallet_amount_used` to subtract).
    payment_amount = (
        min(Decimal(str(settings_row.cod_token_advance_amount)), Decimal(str(total)))
        if payment_type == PaymentType.COD_TOKEN_ADVANCE
        else total
    )
    db.add(Payment(order_id=order.id, payment_type=payment_type, amount=payment_amount))

    if payment_type in (PaymentType.COD, PaymentType.COD_TOKEN_ADVANCE):
        create_remittance_for_order(db, order)

    if payment_type == PaymentType.COD:
        # A staff-confirmed order is attributed to the staff member who
        # took the call, unlike place_order's online path (staff_id=None,
        # a system auto-confirm) — this one really was a staff action.
        transition_order_status(db, order, OrderStatus.CONFIRMED, staff_id=staff_id)

    # Does not commit — unlike place_order, this is a staff-attributable
    # action (RBAC-3): the caller (orders/router.py) commits this
    # alongside its own audit_log row, then calls finalize_manual_order
    # for the post-commit notification/low-stock-alert steps.
    db.flush()
    return order, stock_before_by_variant


def finalize_manual_order(db: Session, order: Order, stock_before_by_variant: dict[str, int]) -> None:
    """Call only after the router's commit — same "notify/alert after
    commit, never before" rule place_order follows."""
    db.refresh(order)
    if order.status == OrderStatus.CONFIRMED:
        notify_order_status(db, order)
    for variant_id, stock_before in stock_before_by_variant.items():
        variant = db.get(ProductVariant, variant_id)
        if variant is None:
            continue
        product = db.get(Product, variant.product_id)
        if product is None:
            continue
        maybe_alert_low_stock(db, variant, product, stock_before=stock_before)


def get_order_or_404(db: Session, order_id: str) -> Order:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_logs))
        .where(Order.id == order_id)
    )
    order = db.execute(stmt).scalar_one_or_none()
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return order


def _primary_image_url(product: Product) -> str | None:
    """Same small per-module helper as products/service.py and
    cart/service.py — a genuinely shared *idea* (primary image, else
    first, else none) but trivial enough that this codebase's own
    convention is to keep a private copy per module rather than a shared
    utility for it."""
    for image in product.images:
        if image.is_primary:
            return image.url
    return product.images[0].url if product.images else None


def build_order_line_items(db: Session, order: Order) -> list[dict]:
    """Shared by the order-detail API response and the PDF documents
    (WP08-T42) so the two views of an order's line items can never drift —
    the same reasoning as the shared tax engine (TAX-3)."""
    items_out = []
    for item in order.items:
        variant = db.get(ProductVariant, item.variant_id)
        product = db.get(Product, variant.product_id) if variant else None
        items_out.append(
            {
                "id": item.id,
                "variant_id": item.variant_id,
                "product_name": product.name if product else "",
                "size": variant.size if variant else "",
                "color": variant.color if variant else "",
                "quantity": item.quantity,
                "price_at_purchase": float(item.price_at_purchase),
                "line_total": float(item.price_at_purchase) * item.quantity,
                "product_image_url": _primary_image_url(product) if product else None,
            }
        )
    return items_out


def get_display_address(db: Session, order: Order) -> Address:
    address = db.get(Address, order.address_id)
    if address is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order address not found")
    return address


def get_customer_display_name(db: Session, order: Order) -> str:
    if order.customer_id:
        customer = db.get(Customer, order.customer_id)
        if customer is not None and customer.name:
            return customer.name
    return order.guest_phone or "Customer"


def self_service_cancel(
    db: Session, order: Order, *, customer_id: str, gateway: PaymentGateway | None = None
) -> Order:
    """Module 4.3 — allowed only strictly before the configured cutoff
    status (default 'packed'). A payment already captured through the
    gateway is refunded first — see refund_captured_payment_on_cancel."""
    if order.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")

    settings_row = get_or_create_settings(db)
    try:
        cutoff_index = _FORWARD_SEQUENCE.index(OrderStatus(settings_row.cancellation_cutoff_status))
    except ValueError:
        cutoff_index = _FORWARD_SEQUENCE.index(OrderStatus.PACKED)

    try:
        current_index = _FORWARD_SEQUENCE.index(order.status)
    except ValueError:
        current_index = len(_FORWARD_SEQUENCE)  # Cancelled/Returned: never cancellable

    if current_index >= cutoff_index:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This order has already been {order.status.value} and can no longer be self-cancelled. "
            "Please contact support.",
        )

    refund_captured_payment_on_cancel(db, order, gateway=gateway)
    transition_order_status(db, order, OrderStatus.CANCELLED, staff_id=None, note="Self-service cancellation")
    restocked_variant_ids = getattr(order, "_pending_restock_variant_ids", None) or []
    db.commit()
    db.refresh(order)
    notify_order_status(db, order)
    # See transition_order_status's own comment on why this fires here,
    # after commit, rather than inside _restock_cancelled_order itself.
    for variant_id in restocked_variant_ids:
        variant = db.get(ProductVariant, variant_id)
        if variant is not None:
            notify_restock_alerts(db, variant)
    return order


def expire_stale_placed_orders(db: Session) -> int:
    """Called from a Celery beat task (app/tasks/order_tasks.py). A
    pentest pass found stock deducted at placement (_deduct_stock_or_raise
    above) was never released for an order that stays PLACED forever — a
    plain COD order transitions straight to CONFIRMED with nothing left
    to collect upfront (see place_order's own fully_covered_by_wallet/
    payment_type branch), but a PREPAID_FULL or COD_TOKEN_ADVANCE order
    sits at PLACED until a real payment actually lands, and nothing ever
    expired one that never did. Proven live: a single guest's unpaid
    prepaid order for a variant's entire stock left it permanently
    unavailable to every other shopper, with no way for staff to even
    notice besides manually scanning the order list.

    Cancelling reuses transition_order_status's own CANCELLED path, which
    already restocks. Row-locks each Payment before re-checking its
    status: the scan above runs on a stale, unlocked snapshot, and a real
    payment webhook could confirm the exact same order in the gap between
    that scan and this function actually processing it.

    Committed one order at a time — mirroring csv_io.py's own "one bad
    row must not sink the batch" reasoning: a problem restocking or
    notifying for one stale order must not leave every other stale order
    sitting unexpired for another whole scan interval.
    """
    settings = get_settings()
    cutoff = utcnow() - timedelta(minutes=settings.ORDER_PAYMENT_TIMEOUT_MINUTES)
    stale_order_ids = list(
        db.execute(
            select(Order.id)
            .join(Payment, Payment.order_id == Order.id)
            .where(
                Order.status == OrderStatus.PLACED,
                Order.created_at < cutoff,
                Payment.status == PaymentStatus.PENDING,
                Payment.payment_type.in_((PaymentType.PREPAID_FULL, PaymentType.COD_TOKEN_ADVANCE)),
            )
        ).scalars().all()
    )
    expired_count = 0
    for order_id in stale_order_ids:
        try:
            order = db.get(Order, order_id)
            if order is None or order.status != OrderStatus.PLACED:
                continue  # already resolved since the scan above
            payment = db.execute(
                select(Payment).where(Payment.order_id == order.id).with_for_update()
            ).scalar_one_or_none()
            if payment is None or payment.status != PaymentStatus.PENDING:
                continue  # paid (or otherwise resolved) between the scan and this lock
            transition_order_status(
                db, order, OrderStatus.CANCELLED, staff_id=None,
                note=f"Auto-cancelled: no payment received within {settings.ORDER_PAYMENT_TIMEOUT_MINUTES} minutes",
            )
            restocked_variant_ids = getattr(order, "_pending_restock_variant_ids", None) or []
            payment.status = PaymentStatus.FAILED
            db.commit()
            db.refresh(order)
            notify_order_status(db, order)
            for variant_id in restocked_variant_ids:
                variant = db.get(ProductVariant, variant_id)
                if variant is not None:
                    notify_restock_alerts(db, variant)
            expired_count += 1
        except Exception:
            db.rollback()
            logger.exception("order_auto_expire_failed", extra={"order_id": order_id})
    return expired_count
