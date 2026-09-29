"""GST invoice / packing slip / shipping label PDF generation.

Ref: Master Plan WP08-T42 done-when — "Invoice matches checkout totals
exactly (TAX-2)." The invoice template reads `order.subtotal`,
`.cgst_amount`, `.sgst_amount`, `.igst_amount`, and `.total` directly off
the stored `Order` row — the same values `settings.tax.compute_tax`
produced once at placement (WP06) and that the checkout quote (WP05)
showed the shopper. Nothing here recomputes tax; it can't disagree with
what was actually charged.
"""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy.orm import Session
from weasyprint import HTML

from app.modules.orders import service as order_service
from app.modules.orders.models import Order
from app.modules.payments.models import Payment
from app.modules.settings.service import get_or_create_settings

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent / "templates"
_env = Environment(loader=FileSystemLoader(_TEMPLATES_DIR), autoescape=True)


def _deny_resource_fetch(url, *args, **kwargs):
    # These templates are text-only with inline CSS. No document render
    # needs network access or local files, including URLs introduced by
    # a future template edit. Keep the renderer isolated from both.
    raise ValueError("External PDF resources are disabled")


def _render_pdf(html: str) -> bytes:
    return HTML(string=html, url_fetcher=_deny_resource_fetch).write_pdf(presentational_hints=False)


def _common_context(db: Session, order: Order) -> dict:
    address = order_service.get_display_address(db, order)
    settings_row = get_or_create_settings(db)
    return {
        "order": order,
        "items": order_service.build_order_line_items(db, order),
        "address": address,
        "customer_display_name": order_service.get_customer_display_name(db, order),
        "business_name": settings_row.business_name or "The Store",
        "gst_number": settings_row.gst_number,
    }


def render_invoice_pdf(db: Session, order: Order) -> bytes:
    html = _env.get_template("invoice.html").render(**_common_context(db, order))
    return _render_pdf(html)


def render_packing_slip_pdf(db: Session, order: Order) -> bytes:
    html = _env.get_template("packing_slip.html").render(**_common_context(db, order))
    return _render_pdf(html)


def render_shipping_label_pdf(db: Session, order: Order) -> bytes:
    context = _common_context(db, order)
    payment = db.query(Payment).filter(Payment.order_id == order.id).one_or_none()
    context["payment_type"] = payment.payment_type.value if payment else None
    context["cod_amount_due"] = float(order.total) if payment and payment.payment_type.value == "cod" else 0.0
    html = _env.get_template("shipping_label.html").render(**context)
    return _render_pdf(html)
