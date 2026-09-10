"""Dashboard summary + sales reporting — Reconciled Spec Module 8.

Ref: Master Plan WP09. No new tables — everything here is an aggregation
query over orders/order_items, per the spec's own Technical Implementation
note for Module 8.2.
"""
import csv
import io
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import ist_today_utc_bounds
from app.modules.orders.models import Order, OrderItem, OrderStatus
from app.modules.products.models import Category, Product, ProductVariant
from app.modules.reporting.schemas import (
    DashboardSummaryOut,
    LowStockVariantOut,
    SalesReportOut,
    SalesReportRowOut,
    TopSellingProductOut,
)

# Cancelled orders never generated real revenue or a real sale — every
# aggregation below excludes them explicitly rather than counting them and
# hoping a later "minus refunds" step fixes it.
_NON_CANCELLED = Order.status != OrderStatus.CANCELLED


def get_dashboard_summary(db: Session, *, low_stock_limit: int = 20, top_products_limit: int = 5) -> DashboardSummaryOut:
    today_start, today_end = ist_today_utc_bounds()

    today_orders_count = db.execute(
        select(func.count())
        .select_from(Order)
        .where(Order.created_at >= today_start, Order.created_at < today_end, _NON_CANCELLED)
    ).scalar_one()

    today_revenue = db.execute(
        select(func.coalesce(func.sum(Order.total), 0))
        .where(Order.created_at >= today_start, Order.created_at < today_end, _NON_CANCELLED)
    ).scalar_one()

    pending_to_pack_count = db.execute(
        select(func.count()).select_from(Order).where(Order.status == OrderStatus.CONFIRMED)
    ).scalar_one()

    low_stock_stmt = (
        select(ProductVariant, Product)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(
            ProductVariant.is_active.is_(True),
            ProductVariant.stock_qty > 0,
            ProductVariant.stock_qty <= Product.low_stock_threshold,
        )
        .order_by(ProductVariant.stock_qty)
        .limit(low_stock_limit)
    )
    low_stock = [
        LowStockVariantOut(
            product_id=product.id, product_name=product.name, variant_id=variant.id,
            size=variant.size, color=variant.color, stock_qty=variant.stock_qty,
            low_stock_threshold=product.low_stock_threshold,
        )
        for variant, product in db.execute(low_stock_stmt).all()
    ]

    top_products_stmt = (
        select(
            Product.id,
            Product.name,
            func.sum(OrderItem.quantity).label("units_sold"),
            func.sum(OrderItem.quantity * OrderItem.price_at_purchase).label("revenue"),
        )
        .select_from(OrderItem)
        .join(Order, OrderItem.order_id == Order.id)
        .join(ProductVariant, OrderItem.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(_NON_CANCELLED)
        .group_by(Product.id, Product.name)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(top_products_limit)
    )
    top_products = [
        TopSellingProductOut(product_id=row.id, product_name=row.name, units_sold=int(row.units_sold), revenue=float(row.revenue))
        for row in db.execute(top_products_stmt).all()
    ]

    return DashboardSummaryOut(
        today_orders_count=today_orders_count,
        today_revenue=float(today_revenue),
        pending_to_pack_count=pending_to_pack_count,
        low_stock_variants=low_stock,
        top_selling_products=top_products,
    )


def _sales_report_query(
    db: Session, *, date_from: date | None, date_to: date | None, category_id: str | None, product_id: str | None
):
    stmt = (
        select(Order, OrderItem, ProductVariant, Product, Category)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(ProductVariant, OrderItem.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .join(Category, Product.category_id == Category.id)
        .where(_NON_CANCELLED)
        .order_by(Order.created_at.desc())
    )
    if date_from is not None:
        stmt = stmt.where(Order.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to is not None:
        stmt = stmt.where(Order.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    if category_id is not None:
        stmt = stmt.where(Category.id == category_id)
    if product_id is not None:
        stmt = stmt.where(Product.id == product_id)
    return db.execute(stmt).all()


def get_sales_report(
    db: Session, *, date_from: date | None = None, date_to: date | None = None,
    category_id: str | None = None, product_id: str | None = None,
) -> SalesReportOut:
    rows_raw = _sales_report_query(db, date_from=date_from, date_to=date_to, category_id=category_id, product_id=product_id)

    rows = [
        SalesReportRowOut(
            order_id=order.id, order_date=order.created_at, order_status=order.status.value,
            product_id=product.id, product_name=product.name,
            category_id=category.id, category_name=category.name,
            size=variant.size, color=variant.color,
            quantity=item.quantity, unit_price=float(item.price_at_purchase),
            line_total=float(item.price_at_purchase) * item.quantity,
        )
        for order, item, variant, product, category in rows_raw
    ]
    return SalesReportOut(
        rows=rows,
        total_quantity=sum(r.quantity for r in rows),
        total_revenue=sum(r.line_total for r in rows),
        date_from=date_from,
        date_to=date_to,
    )


def render_sales_report_csv(report: SalesReportOut) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["order_id", "order_date", "order_status", "product_name", "category_name", "size", "color", "quantity", "unit_price", "line_total"]
    )
    for row in report.rows:
        writer.writerow(
            [
                row.order_id, row.order_date.isoformat(), row.order_status, row.product_name, row.category_name,
                row.size, row.color, row.quantity, f"{row.unit_price:.2f}", f"{row.line_total:.2f}",
            ]
        )
    writer.writerow([])
    writer.writerow(["", "", "", "", "", "", "TOTAL", report.total_quantity, "", f"{report.total_revenue:.2f}"])
    return buffer.getvalue()
