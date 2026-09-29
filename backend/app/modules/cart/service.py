"""Cart service: persistent guest/account carts, guest→account merge on
login, and pre-checkout stock validation.

Ref: Master Plan WP05-T22/T23/T24. `send_abandoned_cart_reminders` at the
bottom is WP21 (Phase 3) — see its own docstring.
"""
import secrets
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.logging import get_logger
from app.core.time import is_ist_daytime, utcnow
from app.modules.cart.models import Cart, CartItem
from app.modules.cart.schemas import CartItemOut, CartOut
from app.modules.coupons import service as coupons_service
from app.modules.coupons.service import ScopedCartLine
from app.modules.customers.models import Customer
from app.modules.customers.service import normalize_phone
from app.modules.products.models import Product, ProductVariant
from app.tasks.notification_tasks import send_whatsapp_template

logger = get_logger(__name__)


def _new_guest_token() -> str:
    return secrets.token_urlsafe(32)


def get_or_create_cart(db: Session, *, customer: Customer | None, guest_session_token: str | None) -> Cart:
    """Module 2.1 — a cart survives a closed tab: it's looked up by
    customer_id (registered) or guest_session_token (anonymous), never
    created fresh on every request."""
    if customer is not None:
        stmt = select(Cart).where(Cart.customer_id == customer.id).options(selectinload(Cart.items))
        cart = db.execute(stmt).scalar_one_or_none()
        if cart is None:
            cart = Cart(customer_id=customer.id)
            db.add(cart)
            db.commit()
            db.refresh(cart)
        return cart

    if guest_session_token:
        stmt = select(Cart).where(Cart.guest_session_token == guest_session_token).options(
            selectinload(Cart.items)
        )
        cart = db.execute(stmt).scalar_one_or_none()
        if cart is not None:
            return cart

    cart = Cart(guest_session_token=guest_session_token or _new_guest_token())
    db.add(cart)
    db.commit()
    db.refresh(cart)
    return cart


def _get_variant_or_404(db: Session, variant_id: str) -> ProductVariant:
    variant = db.get(ProductVariant, variant_id)
    if variant is None or not variant.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    # A pentest pass found a variant whose *product* had been withdrawn
    # (Product.is_active False — hidden from the catalogue/PDP) could
    # still be added to a cart directly by variant_id, and from there
    # checked out normally: `variant.is_active` alone says nothing about
    # whether the product it belongs to is still on sale.
    product = db.get(Product, variant.product_id)
    if product is None or not product.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    return variant


def add_item(db: Session, cart: Cart, *, variant_id: str, quantity: int) -> Cart:
    variant = _get_variant_or_404(db, variant_id)
    existing = db.execute(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant_id)
    ).scalar_one_or_none()
    if existing is not None:
        existing.quantity = min(existing.quantity + quantity, max(variant.stock_qty, existing.quantity))
    else:
        if variant.stock_qty <= 0:
            # A pentest pass found a genuinely sold-out variant could
            # still be added at quantity 1 (the old cap floor was
            # unconditionally max(stock_qty, 1)). There's no legitimate
            # reason to let a shopper add something the store has zero
            # of — `OutOfStockBehavior.NOTIFY_ME` is this app's actual
            # answer to "tell me when it's back," not a phantom cart
            # line. An *existing* line (the `if` branch above) is left
            # alone if it later goes out of stock — that's not adding
            # anything new, and the shopper's own quantity is never
            # grown past what's really available.
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This item is currently out of stock")
        db.add(CartItem(cart_id=cart.id, variant_id=variant_id, quantity=min(quantity, variant.stock_qty)))
    # Adding/removing a CartItem child row never issues an UPDATE against
    # this cart row, so `onupdate` alone wouldn't move `updated_at` — set
    # it explicitly (WP21's abandoned-cart scan reads it as "last activity").
    cart.updated_at = utcnow()
    db.commit()
    db.refresh(cart)
    return cart


def update_item_quantity(db: Session, cart: Cart, item_id: str, quantity: int) -> Cart:
    item = db.get(CartItem, item_id)
    if item is None or item.cart_id != cart.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cart item not found")
    # Capped at real stock, same as `add_item`'s existing-item branch —
    # but never shrunk below the quantity the line already had. An
    # earlier fix here used `max(stock_qty, 1)`, which floored an
    # out-of-stock line at 1 regardless of what the shopper already had:
    # re-submitting an unrelated PATCH (or even the exact same value)
    # on a line that had since gone out of stock would silently shrink
    # it. `max(stock_qty, item.quantity)` mirrors `add_item`'s own
    # never-below-current invariant instead.
    variant = db.get(ProductVariant, item.variant_id)
    item.quantity = min(quantity, max(variant.stock_qty, item.quantity)) if variant is not None else quantity
    cart.updated_at = utcnow()
    db.commit()
    db.refresh(cart)
    return cart


def remove_item(db: Session, cart: Cart, item_id: str) -> Cart:
    item = db.get(CartItem, item_id)
    if item is None or item.cart_id != cart.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cart item not found")
    db.delete(item)
    cart.updated_at = utcnow()
    db.commit()
    db.refresh(cart)
    return cart


def merge_guest_cart_into_account(db: Session, *, customer: Customer, guest_session_token: str | None) -> None:
    """Module 2.1 / IDN-2 — quantities combine up to available stock on
    login. Runs before the caller issues tokens for the newly-logged-in
    session, so the account cart is ready the moment the response returns."""
    if not guest_session_token:
        return
    guest_cart = db.execute(
        select(Cart).where(Cart.guest_session_token == guest_session_token).options(selectinload(Cart.items))
    ).scalar_one_or_none()
    if guest_cart is None or guest_cart.customer_id is not None:
        return

    account_cart = get_or_create_cart(db, customer=customer, guest_session_token=None)

    for guest_item in guest_cart.items:
        variant = db.get(ProductVariant, guest_item.variant_id)
        if variant is None:
            continue
        existing = db.execute(
            select(CartItem).where(CartItem.cart_id == account_cart.id, CartItem.variant_id == guest_item.variant_id)
        ).scalar_one_or_none()
        if existing is not None:
            combined = existing.quantity + guest_item.quantity
            existing.quantity = min(combined, max(variant.stock_qty, existing.quantity))
        else:
            db.add(
                CartItem(
                    cart_id=account_cart.id,
                    variant_id=guest_item.variant_id,
                    quantity=min(guest_item.quantity, max(variant.stock_qty, 1)),
                )
            )
    if guest_cart.items:
        # Only counts as activity on the account cart if the guest cart
        # actually had items to merge in — an empty guest cart merging in
        # is a login-time no-op, not a shopping action.
        account_cart.updated_at = utcnow()
    db.delete(guest_cart)
    db.commit()


def _primary_image_url(product: Product) -> str | None:
    for image in product.images:
        if image.is_primary:
            return image.url
    return None


def _item_out(item: CartItem, variant: ProductVariant, product: Product) -> CartItemOut:
    in_stock_qty = max(variant.stock_qty, 0)
    warning = None
    # A pentest pass found a variant a staff member deactivated after it
    # was added stayed silent in the cart — `stock_warning` only ever
    # looked at `quantity > stock_qty`, so a deactivated variant with
    # plenty of stock left showed no warning at all until checkout
    # rejected it outright with no advance notice. A later pass found the
    # same gap for the *product* being withdrawn (Product.is_active
    # False) while a variant of it sat in an existing cart — checkout
    # (_deduct_stock_or_raise) blocks it, but the cart itself said
    # nothing until then.
    if not variant.is_active or not product.is_active:
        warning = "No longer available"
    elif item.quantity > in_stock_qty:
        warning = (
            f"Only {in_stock_qty} left in stock"
            if in_stock_qty > 0
            else "No longer in stock"
        )
    return CartItemOut(
        id=item.id,
        variant_id=variant.id,
        product_id=product.id,
        product_name=product.name,
        product_slug=product.slug,
        size=variant.size,
        color=variant.color,
        unit_price=float(variant.price),
        quantity=item.quantity,
        line_total=float(variant.price) * item.quantity,
        available_stock=in_stock_qty,
        stock_warning=warning,
        image_url=_primary_image_url(product),
    )


def _resolve_coupon_identity(db: Session, *, customer_id: str | None, guest_phone: str | None) -> str | None:
    """The identity `validate_coupon`'s per-user check runs against. An
    authenticated `customer_id` is used as-is. A guest who's supplied
    their checkout phone gets looked up — read-only, this never creates
    a `Customer` row — so the same per-user limit `redeem_coupon`
    enforces at payment also applies to their pre-payment quote (a
    pentest pass found it silently didn't). A phone with no existing
    row has, by definition, no redemption history, so `None` correctly
    falls through to today's "can't tell, don't block" behavior."""
    if customer_id is not None or not guest_phone:
        return customer_id
    phone = normalize_phone(guest_phone)
    existing = db.execute(select(Customer).where(Customer.phone == phone)).scalar_one_or_none()
    return existing.id if existing is not None else None


def get_cart_detail(
    db: Session, cart: Cart, *, customer_id: str | None = None, guest_phone: str | None = None
) -> CartOut:
    items_out: list[CartItemOut] = []
    scoped_lines: list[ScopedCartLine] = []
    for item in cart.items:
        variant = db.get(ProductVariant, item.variant_id)
        if variant is None:
            continue
        product = db.get(Product, variant.product_id)
        if product is None:
            continue
        items_out.append(_item_out(item, variant, product))
        scoped_lines.append(
            ScopedCartLine(
                product_id=product.id,
                category_id=product.category_id,
                line_total=Decimal(str(variant.price)) * item.quantity,
            )
        )

    subtotal = sum(i.line_total for i in items_out)

    coupon_discount = 0.0
    coupon_invalid_reason = None
    if cart.coupon_code:
        coupon_identity = _resolve_coupon_identity(db, customer_id=customer_id, guest_phone=guest_phone)
        result = coupons_service.validate_coupon(
            db,
            code=cart.coupon_code,
            customer_id=coupon_identity,
            cart_lines=scoped_lines,
            subtotal=Decimal(str(subtotal)),
        )
        if result.valid:
            coupon_discount = result.discount_amount
        else:
            coupon_invalid_reason = result.reason

    return CartOut(
        id=cart.id,
        guest_session_token=cart.guest_session_token,
        items=items_out,
        subtotal=subtotal,
        coupon_code=cart.coupon_code,
        coupon_discount=coupon_discount,
        coupon_invalid_reason=coupon_invalid_reason,
        has_stock_warnings=any(i.stock_warning for i in items_out),
    )


def apply_coupon(db: Session, cart: Cart, *, code: str, customer_id: str | None) -> CartOut:
    # Store the coupon's canonical code when one matches (case/whitespace
    # insensitive lookup), so every later read sees the same spelling the
    # admin created; an unknown code is kept as typed and reported as
    # "not found" by the validation below.
    matched = coupons_service.find_coupon_by_code(db, code)
    cart.coupon_code = matched.code if matched is not None else code.strip()
    db.commit()
    db.refresh(cart)
    detail = get_cart_detail(db, cart, customer_id=customer_id)
    if not detail.coupon_discount and detail.coupon_invalid_reason:
        # Don't silently keep an invalid code applied — Module 2.8: "show a
        # specific reason, not a generic error," which we do via the
        # exception below; the cart itself reverts to no-coupon state.
        cart.coupon_code = None
        db.commit()
        db.refresh(cart)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail.coupon_invalid_reason)
    return detail


def remove_coupon(db: Session, cart: Cart) -> CartOut:
    cart.coupon_code = None
    db.commit()
    db.refresh(cart)
    return get_cart_detail(db, cart)


def validate_stock_before_checkout(db: Session, cart: Cart) -> list[str]:
    """STK-2 — the shopper is warned before payment, never after. Called
    explicitly as a checkout-flow step (and again server-side inside order
    placement in WP06, which is the actual enforcement point)."""
    detail = get_cart_detail(db, cart)
    return [f"{i.product_name} ({i.size}/{i.color}): {i.stock_warning}" for i in detail.items if i.stock_warning]


# No owner-configurable knob for this in the spec's schema (same
# un-spec'd-tunable treatment as WP20's BATCH_SIZE/BATCH_DELAY_SECONDS) —
# paired with the beat schedule's own every-2-hours interval
# (celery_app.py), so a cart typically gets its one reminder on the first
# or second scan after it actually goes idle.
ABANDONMENT_IDLE_HOURS = 3


def send_abandoned_cart_reminders(db: Session) -> int:
    """Master Plan WP21 / spec's own "abandoned_cart_reminder (optional,
    Phase 3, Celery beat task)" line. Called from app/tasks/cart_tasks.py's
    beat task with its own worker-owned session — never from a live
    request.

    Eligible cart = belongs to a customer (customer_id set — a guest cart
    identified only by guest_session_token has no phone to message), has
    at least one item (an order placed from this cart already clears its
    items — see orders/service.py and payments/service.py's cart-clearing
    on confirm — so a non-empty cart already means "not yet converted"),
    and has sat unchanged for at least ABANDONMENT_IDLE_HOURS.

    Sends at most one reminder per abandonment episode: once sent,
    `last_reminder_sent_at` is stamped to now, and a cart whose
    `updated_at` hasn't moved past that since won't be reminded again —
    it only becomes eligible again if the shopper actually touches the
    cart (add/update/remove an item, or a login-time guest-cart merge)
    and then goes idle once more. This is deliberately not gated on
    `customers.marketing_consent` (WP18): like wishlist's restock/
    price-drop alerts, this is triggered by the shopper's own cart
    action, not a marketing broadcast — see whatsapp/templates.py's
    registry comment on why this template is "utility", not "marketing".

    Returns the number of reminders sent (used by the calling task's log
    line, and by tests).

    A pentest pass found the beat schedule this runs on (every 2 hours,
    around the clock) lands at IST hours like 1:30am/3:30am — fine for a
    transactional order update, not for a promotional-adjacent nudge.
    `is_ist_daytime()` makes an off-hours scan a clean no-op; every
    still-eligible cart is picked up again on the next in-window scan,
    nothing is lost, just delayed to a reasonable hour.

    A pentest pass found this committed only once, at the very end of the
    scan: a broker failure partway through the loop (or any other
    exception on a later cart) raised straight out of `.delay()`,
    crashing the whole task before that single commit ever ran — rolling
    back `last_reminder_sent_at` for every cart already reminded earlier
    in *this same scan*, even though the real WhatsApp send for each of
    those had already gone out for real (synchronously enqueued, not
    something a DB rollback can take back). The next scan then saw those
    carts as never-reminded and sent every one of them a duplicate
    message. Committing per-cart, right after each attempt, means an
    earlier cart's success is durable before a later cart's failure can
    ever affect it; guarding the `.delay()` call itself means one
    broker hiccup skips just that cart (to be retried on the next scan)
    instead of aborting the remaining carts in this one.
    """
    if not is_ist_daytime():
        return 0
    cutoff = utcnow() - timedelta(hours=ABANDONMENT_IDLE_HOURS)
    stmt = (
        select(Cart)
        .where(Cart.customer_id.isnot(None), Cart.updated_at <= cutoff)
        .options(selectinload(Cart.items))
    )
    sent = 0
    for cart in db.execute(stmt).scalars().all():
        if not cart.items:
            continue
        if cart.last_reminder_sent_at is not None and cart.last_reminder_sent_at >= cart.updated_at:
            continue  # already reminded since this cart last changed
        customer = db.get(Customer, cart.customer_id)
        # A pentest pass found this never checked `phone_verified_at` —
        # an account registered by email/password (which takes an
        # arbitrary phone with no OTP step, see Customer.phone_verified_at's
        # own comment) could accumulate a cart and have this reminder
        # texted to a stranger's real number. Same gate
        # wishlist/service.py::notify_restock_alerts already applies at
        # send time for the identical reason.
        if customer is None or not customer.is_active or customer.phone_verified_at is None:
            continue
        # A pentest pass found a customer who explicitly replied STOP
        # (whatsapp/service.py's own inbound opt-out webhook, F69) still
        # got these — this reminder was never gated on `marketing_consent`
        # (see this function's own docstring on why), so a plain "STOP
        # means no more broadcasts" flag never reached it. See
        # Customer.whatsapp_opted_out_at's own comment for why it's a
        # separate, broader signal.
        if customer.whatsapp_opted_out_at is not None:
            continue
        # Claim the reminder atomically *before* sending, then send. A pentest
        # pass found two bugs in the old "send, then stamp" order:
        #
        # 1. The stamp itself bumped `carts.updated_at` (its `onupdate`) a
        #    hair after `last_reminder_sent_at`, so the "already reminded
        #    since this cart last changed" test (`last_reminder_sent_at >=
        #    updated_at`) was never true — a cart nobody touched was
        #    re-reminded on *every* daytime scan once it was idle again.
        #    The claim below pins `updated_at` to its current value (an
        #    explicit value suppresses `onupdate`), so only a real shopper
        #    edit can make the cart eligible for another reminder.
        # 2. Nothing stopped two scan runs overlapping (a second beat
        #    scheduler process, or a slow scan still going when the next
        #    fires) from both reading the same carts as never-reminded and
        #    both sending. The conditional UPDATE matches a row only for
        #    whichever run gets there first; the other sees rowcount 0.
        now = utcnow()
        previous_reminder = cart.last_reminder_sent_at
        claimed = db.execute(
            update(Cart)
            .where(
                Cart.id == cart.id,
                or_(Cart.last_reminder_sent_at.is_(None), Cart.last_reminder_sent_at < Cart.updated_at),
            )
            .values(last_reminder_sent_at=now, updated_at=Cart.updated_at)
        ).rowcount
        db.commit()
        if claimed != 1:
            continue  # another scan run claimed this cart first
        try:
            send_whatsapp_template.delay(
                to=customer.phone, template_name="abandoned_cart_reminder",
                params={"customer_name": customer.name or "there", "item_count": str(len(cart.items))},
                customer_id=customer.id,
            )
        except Exception:
            logger.exception("abandoned_cart_reminder_enqueue_failed", extra={"cart_id": cart.id})
            # Never queued, so give the claim back — the next scan retries.
            db.execute(
                update(Cart).where(Cart.id == cart.id)
                .values(last_reminder_sent_at=previous_reminder, updated_at=Cart.updated_at)
            )
            db.commit()
            continue
        sent += 1
    return sent
