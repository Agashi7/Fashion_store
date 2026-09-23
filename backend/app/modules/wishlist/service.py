"""Wishlist — Reconciled Spec Module 1.8.

Ref: Master Plan WP16. Restock/discount alerts "reuse the existing
Celery notification tasks" per the spec's own Technical Implementation
note — both fire through the same `send_whatsapp_template` task every
other WhatsApp send in this codebase uses.

No de-duplication/suppression tracking beyond the schema the spec
itself defines (customer_id, variant_id, notify_on_restock,
notify_on_discount, created_at — no "already notified" column): each
0->positive stock transition and each price decrease fires a fresh
alert. For a single small store where these are staff-triggered,
manual actions (adjust_stock, a price edit), not high-frequency
automated ones, that's an acceptable simplification, not a silent gap —
flagging it here rather than inventing an extra column the spec doesn't
list.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.cart.models import Cart
from app.modules.cart.service import add_item
from app.modules.customers.models import Customer
from app.modules.products.models import Product, ProductVariant
from app.modules.wishlist.models import Wishlist
from app.modules.wishlist.schemas import WishlistAddIn, WishlistItemOut
from app.tasks.notification_tasks import send_whatsapp_template


def add_to_wishlist(db: Session, *, customer_id: str, payload: WishlistAddIn) -> Wishlist:
    """Upserts: re-adding an already-wishlisted variant just updates its
    notify flags rather than raising a 409 — one call covers both "save
    this" and "change my alert preferences for it"."""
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

    existing = db.execute(
        select(Wishlist).where(Wishlist.customer_id == customer_id, Wishlist.variant_id == payload.variant_id)
    ).scalar_one_or_none()
    if existing is not None:
        existing.notify_on_restock = payload.notify_on_restock
        existing.notify_on_discount = payload.notify_on_discount
        db.commit()
        db.refresh(existing)
        return existing

    item = Wishlist(
        customer_id=customer_id, variant_id=payload.variant_id,
        notify_on_restock=payload.notify_on_restock, notify_on_discount=payload.notify_on_discount,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def remove_from_wishlist(db: Session, *, customer_id: str, wishlist_id: str) -> None:
    item = db.get(Wishlist, wishlist_id)
    if item is None or item.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wishlist item not found")
    db.delete(item)
    db.commit()


def wishlist_item_out(db: Session, item: Wishlist) -> WishlistItemOut | None:
    variant = db.get(ProductVariant, item.variant_id)
    if variant is None:
        return None  # defensive only — variants are never hard-deleted in this schema
    product = db.get(Product, variant.product_id)
    return WishlistItemOut(
        id=item.id, variant_id=variant.id, product_id=variant.product_id,
        product_name=product.name if product else "", product_slug=product.slug if product else "",
        size=variant.size, color=variant.color, price=float(variant.price),
        in_stock=variant.is_active and (product.is_active if product else False) and variant.stock_qty > 0,
        notify_on_restock=item.notify_on_restock, notify_on_discount=item.notify_on_discount,
        created_at=item.created_at,
    )


def list_wishlist(db: Session, customer_id: str) -> list[WishlistItemOut]:
    stmt = select(Wishlist).where(Wishlist.customer_id == customer_id).order_by(Wishlist.created_at.desc())
    items = db.execute(stmt).scalars().all()
    return [out for item in items if (out := wishlist_item_out(db, item)) is not None]


def move_to_cart(db: Session, *, customer_id: str, wishlist_id: str, cart: Cart, quantity: int) -> Cart:
    """Module 1.8 — "can move an item directly to cart." Removes the
    wishlist entry once it's in the cart; a shopper who changes their
    mind at checkout re-adds it from the PDP like any other item."""
    item = db.get(Wishlist, wishlist_id)
    if item is None or item.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wishlist item not found")

    cart = add_item(db, cart, variant_id=item.variant_id, quantity=quantity)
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
        send_whatsapp_template.delay(
            to=customer.phone, template_name="wishlist_back_in_stock",
            params={"product_name": product.name}, customer_id=customer.id,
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
        send_whatsapp_template.delay(
            to=customer.phone, template_name="wishlist_price_drop",
            params={"product_name": product.name, "new_price": str(new_price)}, customer_id=customer.id,
        )
