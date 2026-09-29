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
from app.core.logging import get_logger
from app.modules.products.models import Product, ProductVariant
from app.tasks.notification_tasks import send_whatsapp_template

logger = get_logger(__name__)


def maybe_alert_low_stock(db: Session, variant: ProductVariant, product: Product, *, stock_before: int) -> None:
    """Fires only on the transition into low stock (stock_before was above
    the threshold, the new stock_qty is at or below it) — never on every
    sale of an item that's already known to be low, which would spam the
    owner's own WhatsApp number on every single unit sold afterward.

    Call only after the stock change itself has committed — same "notify
    after commit, never before" rule orders/notifications.py's own
    notify_order_status follows, and for the identical reason: firing
    this before commit means a later rollback (e.g. an audit-log write
    failing) leaves the owner alerted about a stock level that was never
    actually saved.
    """
    settings = get_settings()
    if not settings.OWNER_WHATSAPP_NUMBER:
        return  # not configured — nothing to send to (v1 config gap, not a code bug)
    threshold = product.low_stock_threshold
    if stock_before > threshold >= variant.stock_qty:
        # A pentest pass found this unguarded: a broker outage (Redis
        # down, a network blip) raised straight out of `.delay()` into a
        # caller (adjust_stock's own router, or an order/return already
        # committed) for whom the underlying change was already durable —
        # surfacing as a 500 for a request that had, in every way that
        # matters, already succeeded.
        try:
            send_whatsapp_template.delay(
                to=settings.OWNER_WHATSAPP_NUMBER,
                template_name="low_stock_alert",
                params={"product_name": f"{product.name} ({variant.size}/{variant.color})", "stock_qty": str(variant.stock_qty)},
            )
        except Exception:
            logger.exception("low_stock_alert_enqueue_failed", extra={"variant_id": variant.id})


def adjust_stock(db: Session, variant_id: str, *, delta: int) -> tuple[ProductVariant, int]:
    """Module 9.4 — manual reconciliation: staff sold a unit in the
    physical shop and records it here (delta=-1) so online stock doesn't
    oversell, or corrects a miscount (positive delta).

    A pentest pass found this read `stock_qty` with a plain, unlocked
    `db.get` — unlike `orders/service.py::_deduct_stock_or_raise`, which
    row-locks before reading for exactly this reason. Proven live
    against real Postgres: a -1 staff adjustment overlapping an order's
    own locked 3-unit deduction landed at 9 instead of 6 — the staff
    write silently clobbered the order's, a genuine lost update that can
    oversell. `with_for_update()` now serializes the two the same way
    placement already does.

    Returns `(variant, stock_before)` rather than just the variant: the
    router used to re-derive `stock_before` itself via its own separate,
    unlocked `db.get` for its audit-log snapshot and low-stock-alert
    comparison — the exact same race, just one step removed. Handing
    back the value actually read under this function's own lock makes
    that a single authoritative read instead of two independent,
    raceable ones.

    A pentest pass found this fired the restock/low-stock WhatsApp alerts
    itself, before the caller's own `db.commit()` (RBAC-3: this function
    only flushes, the router commits alongside its audit row) — a
    rollback after this point (e.g. the audit-log write failing) meant a
    customer/owner got told about a stock change that was never actually
    saved, and the alert's own Redis cooldown key would then suppress the
    real alert once the change genuinely did go through later. Callers
    now fire the alerts themselves, after their own commit — see
    products/router.py::adjust_variant_stock.
    """
    variant = db.execute(
        select(ProductVariant).where(ProductVariant.id == variant_id).with_for_update()
    ).scalar_one_or_none()
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    stock_before = variant.stock_qty
    new_stock = stock_before + delta
    if new_stock < 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Stock cannot go below zero (currently {stock_before})")
    variant.stock_qty = new_stock
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(variant)
    return variant, stock_before


def get_variant_by_barcode(db: Session, barcode: str) -> ProductVariant:
    variant = db.execute(select(ProductVariant).where(ProductVariant.barcode == barcode)).scalar_one_or_none()
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No variant found with this barcode")
    return variant
