"""Stock management — Reconciled Spec Module 9.3/9.4.

Ref: Master Plan WP10. Low-stock thresholds and the out-of-stock/notify-me
toggle already exist as columns from WP04 (they're part of the
consolidated schema's product_variants/products definition, not something
WP10 adds); what WP10 actually adds is behaviour: the owner alert on
crossing into low stock, and the barcode-based manual reconciliation
workflow Module 9.4 describes.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.products.models import Product, ProductVariant
from app.modules.wishlist.service import notify_restock_alerts
from app.tasks.notification_tasks import send_whatsapp_template


def maybe_alert_low_stock(db: Session, variant: ProductVariant, product: Product, *, stock_before: int) -> None:
    """Fires only on the transition into low stock (stock_before was above
    the threshold, the new stock_qty is at or below it) — never on every
    sale of an item that's already known to be low, which would spam the
    owner's own WhatsApp number on every single unit sold afterward."""
    settings = get_settings()
    if not settings.OWNER_WHATSAPP_NUMBER:
        return  # not configured — nothing to send to (v1 config gap, not a code bug)
    threshold = product.low_stock_threshold
    if stock_before > threshold >= variant.stock_qty:
        send_whatsapp_template.delay(
            to=settings.OWNER_WHATSAPP_NUMBER,
            template_name="low_stock_alert",
            params={"product_name": f"{product.name} ({variant.size}/{variant.color})", "stock_qty": str(variant.stock_qty)},
        )


def adjust_stock(db: Session, variant_id: str, *, delta: int) -> ProductVariant:
    """Module 9.4 — manual reconciliation: staff sold a unit in the
    physical shop and records it here (delta=-1) so online stock doesn't
    oversell, or corrects a miscount (positive delta)."""
    variant = db.get(ProductVariant, variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    stock_before = variant.stock_qty
    new_stock = stock_before + delta
    if new_stock < 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Stock cannot go below zero (currently {stock_before})")
    variant.stock_qty = new_stock
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(variant)

    product = db.get(Product, variant.product_id)
    if product is not None:
        maybe_alert_low_stock(db, variant, product, stock_before=stock_before)
    if stock_before == 0 and variant.stock_qty > 0:
        # Module 1.8 — a wishlisted variant coming back from zero stock,
        # for shoppers who opted into restock alerts on it.
        notify_restock_alerts(db, variant)
    return variant


def get_variant_by_barcode(db: Session, barcode: str) -> ProductVariant:
    variant = db.execute(select(ProductVariant).where(ProductVariant.barcode == barcode)).scalar_one_or_none()
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No variant found with this barcode")
    return variant
