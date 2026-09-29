"""Wishlist — Reconciled Spec Module 1.8.

Ref: Master Plan WP16. Restock/discount alerts "reuse the existing
Celery notification tasks" per the spec's own Technical Implementation
note — both fire through the same `send_whatsapp_template` task every
other WhatsApp send in this codebase uses.

De-duplication is a Redis TTL cooldown (`_claim_alert_cooldown`), not a
DB column: the schema still only has what the spec itself defines
(customer_id, variant_id, notify_on_restock, notify_on_discount,
created_at, plus phone_verified_at's own gate — no "already notified"
column). A pentest pass found sending with zero suppression at all let
a staff member toggling a price down/up/down (testing values, a
correction) re-spam every opted-in shopper once per toggle; see
`_claim_alert_cooldown`'s own docstring.
"""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.modules.cart.models import Cart, CartItem
from app.modules.cart.service import add_item
from app.modules.customers.models import Customer
from app.modules.products.models import Product, ProductVariant
from app.modules.wishlist.models import Wishlist
from app.modules.wishlist.schemas import WishlistAddIn, WishlistItemOut
from app.tasks.notification_tasks import send_whatsapp_template

logger = get_logger(__name__)

# A pentest pass found no upper bound at all on a single customer's
# wishlist — every item costs two extra queries in `list_wishlist`
# (bounded below by batching, see that function's own comment), but an
# unbounded row count is still an easy, pointless way to bloat the table.
# Generous for a real shopper (a full seasonal catalogue is nowhere near
# this many variants) — this is a sanity cap, not a product limit.
_MAX_WISHLIST_ITEMS = 200

_ALERT_COOLDOWN_KEY_PREFIX = "wishlist:alert:"


def _claim_alert_cooldown(*, customer_id: str, variant_id: str, kind: str) -> bool:
    """True the first time this exact (customer, variant, kind) fires
    within `WISHLIST_ALERT_COOLDOWN_SECONDS`; False (skip, don't resend)
    if another send already claimed the window. `SET key val NX EX` is
    atomic, so two near-simultaneous triggers (e.g. two rapid price
    edits) can't both claim it and both send. Same Redis-TTL rate-limit
    idiom as `customers/service.py::_check_and_bump_login_rate_limit`,
    kept out of the DB schema on purpose — see this module's own
    docstring."""
    cooldown_seconds = get_settings().WISHLIST_ALERT_COOLDOWN_SECONDS
    if cooldown_seconds <= 0:
        # Redis' SET ... EX rejects a non-positive expiry outright — a
        # deployment that sets this to 0 meaning "no cooldown" would
        # otherwise crash every single alert send instead of getting
        # the "no cooldown" behaviour it asked for.
        return True
    r = get_redis()
    key = f"{_ALERT_COOLDOWN_KEY_PREFIX}{kind}:{customer_id}:{variant_id}"
    return bool(r.set(key, "1", nx=True, ex=cooldown_seconds))


def _send_wishlist_alert(*, customer: Customer, template_name: str, params: dict) -> None:
    """A pentest pass found a broker outage (Redis/Celery unreachable)
    here propagated straight up through `products/stock.py::adjust_stock`
    or `products/service.py::update_variant`, turning an
    already-committed stock/price change into a raw 500 for the staff
    member who made it — the change had already saved; only the
    notification failed. `.delay()` publishes synchronously and can
    raise on a connection failure (WP07-T38's own principle —
    "API failure never blocks an order/payment response" — applies
    here too, just for a staff action instead of a checkout one), so a
    failure here is logged and swallowed rather than left to blow up
    the caller's response or block the rest of this alert batch."""
    try:
        send_whatsapp_template.delay(
            to=customer.phone, template_name=template_name, params=params, customer_id=customer.id,
        )
    except Exception:
        logger.exception(
            "wishlist_alert_enqueue_failed",
            extra={"customer_id": customer.id, "template_name": template_name},
        )


def _existing_entry(db: Session, *, customer_id: str, variant_id: str) -> Wishlist | None:
    return db.execute(
        select(Wishlist).where(Wishlist.customer_id == customer_id, Wishlist.variant_id == variant_id)
    ).scalar_one_or_none()


def _apply_notify_flags(existing: Wishlist, payload: WishlistAddIn) -> None:
    # `None` means "the caller didn't send this flag" — leave it as-is.
    # See WishlistAddIn's own comment on the silent-reset bug this fixes.
    if payload.notify_on_restock is not None:
        existing.notify_on_restock = payload.notify_on_restock
    if payload.notify_on_discount is not None:
        existing.notify_on_discount = payload.notify_on_discount


def add_to_wishlist(db: Session, *, customer_id: str, payload: WishlistAddIn) -> tuple[Wishlist, bool]:
    """Upserts: re-adding an already-wishlisted variant just updates its
    notify flags rather than raising a 409 — one call covers both "save
    this" and "change my alert preferences for it". Returns
    `(item, created)` so the router can answer 201 only for an actual
    new save, 200 for an update to an existing one."""
    variant = db.get(ProductVariant, payload.variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    product = db.get(Product, variant.product_id)
    if product is None or not product.is_active:
        # A pentest pass found a product withdrawn from sale
        # (Product.is_active False) could still be wishlisted — its
        # name/price leaking through WishlistItemOut, and from there
        # bought via move-to-cart, since only variant.is_active was ever
        # checked here. 404, not a "this product is unavailable" 400 —
        # same not-found shape a bad variant_id gets, so a withdrawn
        # product's existence isn't distinguishable from a nonexistent one.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")

    if payload.notify_on_restock or payload.notify_on_discount:
        # A pentest pass found email/password registration (and Google
        # sign-up) accept *any* phone number and mark the account
        # verified with no OTP step — an attacker could sign up with a
        # stranger's real number and opt it into these alerts, making
        # the store's own WhatsApp Business number send that stranger
        # unsolicited messages on every restock/price-drop. Only a
        # phone actually OTP-verified (Customer.phone_verified_at, set
        # solely by customers/service.py::verify_otp) can opt into
        # alerts that page proactively texts a phone number.
        customer = db.get(Customer, customer_id)
        if customer is None or customer.phone_verified_at is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Verify your phone number (via OTP) to turn on restock/price alerts",
            )

    existing = _existing_entry(db, customer_id=customer_id, variant_id=payload.variant_id)
    if existing is not None:
        _apply_notify_flags(existing, payload)
        db.commit()
        db.refresh(existing)
        return existing, False

    count = db.execute(
        select(func.count()).select_from(Wishlist).where(Wishlist.customer_id == customer_id)
    ).scalar_one()
    if count >= _MAX_WISHLIST_ITEMS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Your wishlist is full (max {_MAX_WISHLIST_ITEMS} items) — remove something first",
        )

    item = Wishlist(
        customer_id=customer_id, variant_id=payload.variant_id,
        notify_on_restock=payload.notify_on_restock or False, notify_on_discount=payload.notify_on_discount or False,
    )
    try:
        # A pentest pass found this was a plain check-then-insert: two
        # concurrent adds of the same never-before-wishlisted variant
        # can both pass the `_existing_entry` check above and both
        # attempt the insert, and the loser hits the
        # (customer_id, variant_id) unique constraint as a raw,
        # unhandled IntegrityError -> 500 (only reproducible against
        # Postgres's real row locking, not SQLite's single-writer test
        # runs). A SAVEPOINT here (same pattern as
        # payments/service.py::handle_webhook_event's own replay guard)
        # catches the collision without poisoning the outer transaction,
        # and the loser just falls back to the same upsert the "already
        # existed" branch above takes — the two racing requests end up
        # in exactly the state they would have in serial order, not a 500.
        with db.begin_nested():
            db.add(item)
            db.flush()
    except IntegrityError:
        existing = _existing_entry(db, customer_id=customer_id, variant_id=payload.variant_id)
        if existing is None:
            raise  # not actually a (customer_id, variant_id) collision — re-raise as-is
        _apply_notify_flags(existing, payload)
        db.commit()
        db.refresh(existing)
        return existing, False

    db.commit()
    db.refresh(item)
    return item, True


def remove_from_wishlist(db: Session, *, customer_id: str, wishlist_id: str) -> None:
    item = db.get(Wishlist, wishlist_id)
    if item is None or item.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wishlist item not found")
    db.delete(item)
    db.commit()


def _wishlist_item_out(item: Wishlist, variant: ProductVariant | None, product: Product | None) -> WishlistItemOut | None:
    if variant is None:
        return None  # defensive only — variants are never hard-deleted in this schema
    return WishlistItemOut(
        id=item.id, variant_id=variant.id, product_id=variant.product_id,
        product_name=product.name if product else "", product_slug=product.slug if product else "",
        size=variant.size, color=variant.color, price=float(variant.price),
        in_stock=variant.is_active and (product.is_active if product else False) and variant.stock_qty > 0,
        notify_on_restock=item.notify_on_restock, notify_on_discount=item.notify_on_discount,
        created_at=item.created_at,
    )


def wishlist_item_out(db: Session, item: Wishlist) -> WishlistItemOut | None:
    variant = db.get(ProductVariant, item.variant_id)
    product = db.get(Product, variant.product_id) if variant is not None else None
    return _wishlist_item_out(item, variant, product)


def list_wishlist(db: Session, customer_id: str) -> list[WishlistItemOut]:
    """Capped by `_MAX_WISHLIST_ITEMS` at insert time (add_to_wishlist),
    so this can never return an unbounded number of rows. Batches the
    variant/product lookups into two extra queries total instead of two
    *per item* — a pentest pass flagged the old per-item
    `wishlist_item_out` (still kept above for its one remaining caller,
    router.py's own POST response) as an easy N+1 for a list this size."""
    stmt = select(Wishlist).where(Wishlist.customer_id == customer_id).order_by(Wishlist.created_at.desc())
    items = db.execute(stmt).scalars().all()
    if not items:
        return []

    variant_ids = {item.variant_id for item in items}
    variants = {
        v.id: v for v in db.execute(select(ProductVariant).where(ProductVariant.id.in_(variant_ids))).scalars().all()
    }
    product_ids = {v.product_id for v in variants.values()}
    products = (
        {p.id: p for p in db.execute(select(Product).where(Product.id.in_(product_ids))).scalars().all()}
        if product_ids else {}
    )

    out = []
    for item in items:
        variant = variants.get(item.variant_id)
        product = products.get(variant.product_id) if variant is not None else None
        result = _wishlist_item_out(item, variant, product)
        if result is not None:
            out.append(result)
    return out


def _cart_line_quantity(db: Session, cart: Cart, variant_id: str) -> int:
    line = db.execute(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == variant_id)
    ).scalar_one_or_none()
    return line.quantity if line is not None else 0


def move_to_cart(db: Session, *, customer_id: str, wishlist_id: str, cart: Cart, quantity: int) -> Cart:
    """Module 1.8 — "can move an item directly to cart." Removes the
    wishlist entry once it's in the cart; a shopper who changes their
    mind at checkout re-adds it from the PDP like any other item."""
    item = db.get(Wishlist, wishlist_id)
    if item is None or item.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wishlist item not found")

    # A pentest pass found this deleted the wishlist entry even when
    # `add_item`'s existing-line branch was a silent no-op — e.g. the
    # cart already holds this variant at the full available stock, so
    # `min(existing.quantity + quantity, max(stock_qty, existing.quantity))`
    # doesn't move at all. Nothing was actually moved, so the shopper
    # lost the saved item and got nothing in the cart for it. Comparing
    # the line's quantity before and after catches that silent-no-op
    # case without needing `add_item` itself to report back what it did
    # — an out-and-out failure (e.g. a fully sold-out variant with no
    # existing line) already raises inside `add_item` before any of
    # this runs, so the wishlist entry is left alone there too.
    quantity_before = _cart_line_quantity(db, cart, item.variant_id)
    cart = add_item(db, cart, variant_id=item.variant_id, quantity=quantity)
    quantity_after = _cart_line_quantity(db, cart, item.variant_id)
    if quantity_after <= quantity_before:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Your cart already has all the available stock of this item",
        )

    db.delete(item)
    db.commit()
    db.refresh(cart)
    return cart


def notify_restock_alerts(db: Session, variant: ProductVariant) -> None:
    """Call after a stock change that crosses 0 -> positive (see
    products/stock.py::adjust_stock)."""
    product = db.get(Product, variant.product_id)
    if product is None or not product.is_active:
        # A withdrawn product's wishlisters shouldn't be told "back in
        # stock" for something they still can't see or buy (see
        # add_to_wishlist's own comment on Product.is_active).
        return
    stmt = select(Wishlist).where(Wishlist.variant_id == variant.id, Wishlist.notify_on_restock.is_(True))
    for entry in db.execute(stmt).scalars().all():
        customer = db.get(Customer, entry.customer_id)
        # `phone_verified_at is None` also catches rows opted in before
        # this fix landed (add_to_wishlist now refuses to set these
        # flags for an unverified phone, but doesn't retroactively clear
        # ones already set) — checked again here, at send time, not just
        # at opt-in time, so those existing rows can't still reach an
        # unverified/attacker-claimed number. `not customer.is_active`
        # catches a DPDP-anonymised/deactivated account: a pentest pass
        # found its wishlist rows survived `anonymize_customer` (only
        # addresses are deleted there) and kept firing alerts afterward.
        if customer is None or not customer.is_active or customer.phone_verified_at is None:
            continue
        # A pentest pass found a customer who explicitly replied STOP
        # still got these — never gated on `marketing_consent` (this is
        # shopper-triggered, not a broadcast), so a plain opt-out flag
        # never reached it. See Customer.whatsapp_opted_out_at's own
        # comment for why STOP means something broader than that.
        if customer.whatsapp_opted_out_at is not None:
            continue
        if not _claim_alert_cooldown(customer_id=customer.id, variant_id=variant.id, kind="restock"):
            continue  # already alerted this customer about this variant recently
        _send_wishlist_alert(
            customer=customer, template_name="wishlist_back_in_stock", params={"product_name": product.name}
        )


def notify_discount_alerts(db: Session, variant: ProductVariant, *, new_price: float) -> None:
    """Call after a variant price decrease (see
    products/service.py::update_variant)."""
    product = db.get(Product, variant.product_id)
    if product is None or not product.is_active:
        return
    stmt = select(Wishlist).where(Wishlist.variant_id == variant.id, Wishlist.notify_on_discount.is_(True))
    for entry in db.execute(stmt).scalars().all():
        customer = db.get(Customer, entry.customer_id)
        # See notify_restock_alerts's own comment on why this is
        # rechecked at send time, not just at opt-in time.
        if customer is None or not customer.is_active or customer.phone_verified_at is None:
            continue
        if customer.whatsapp_opted_out_at is not None:
            continue
        if not _claim_alert_cooldown(customer_id=customer.id, variant_id=variant.id, kind="discount"):
            continue  # already alerted this customer about this variant recently
        _send_wishlist_alert(
            customer=customer, template_name="wishlist_price_drop",
            params={"product_name": product.name, "new_price": str(new_price)},
        )
