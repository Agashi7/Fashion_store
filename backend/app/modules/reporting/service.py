"""Dashboard summary + sales reporting — Reconciled Spec Module 8.

Ref: Master Plan WP09 for the sales report/CSV baseline. Master Plan
WP22 ("advanced reporting/export beyond the Phase 2 baseline") added:
real .xlsx export (Module 8.2 names "Excel/CSV" explicitly; WP09 only
ever built CSV) via `_rows_to_xlsx`/`render_*_xlsx`, and a Returns &
Refunds report (`get_returns_report`) — WP09's baseline had zero
visibility into returns, which matters for the owner's own accounting
since a delivered-then-refunded order still shows as full revenue in
the sales report above. Still no new tables for either addition — both
are aggregation queries over existing orders/order_items/returns rows,
same "no new table needed" note WP09 made for the original baseline.
"""
import csv
import io
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.export_safety import sanitize_export_cell
from app.core.stats import percent_change
from app.core.time import ist_date_to_utc_bounds, ist_last_n_days_utc_bounds, ist_today_utc_bounds, utcnow
from app.modules.analytics.models import AnalyticsEvent, AnalyticsEventType
from app.modules.cms.models import ContactMessage
from app.modules.customers.models import Address, Customer
from app.modules.orders import service as orders_service
from app.modules.orders.models import Order, OrderItem, OrderStatus, OrderStatusLog
from app.modules.products.models import Category, Product, ProductVariant
from app.modules.reporting.schemas import (
    CategorySalesOut,
    DailyDashboardStatsOut,
    DashboardSummaryOut,
    LowStockVariantOut,
    MonthlyRevenueOut,
    RecentOrderOut,
    ReturnsReportOut,
    ReturnsReportRowOut,
    SalesReportOut,
    SalesReportRowOut,
    StaffWorkloadOut,
    StateSalesOut,
    TopSellingProductOut,
)
from app.modules.returns.models import Return, ReturnStatus
from app.modules.returns.service import line_refund_amount
from app.modules.reviews.models import Review, ReviewStatus

# Cancelled orders never generated real revenue or a real sale — every
# aggregation below excludes them explicitly rather than counting them and
# hoping a later "minus refunds" step fixes it.
#
# A pentest pass found this was the *only* status ever excluded: a
# PREPAID_FULL order still sitting at PLACED — payment not yet captured,
# the gateway webhook hasn't confirmed it — counted as real revenue and a
# real sale here, identical to a paid one. (A COD order never reaches
# this table still PLACED: orders/service.py::place_order moves plain
# COD straight to CONFIRMED, and COD_TOKEN_ADVANCE only reaches CONFIRMED
# once its advance is actually paid — so PLACED here only ever means
# "prepaid, not yet paid".) RETURNED orders are deliberately still
# counted — a delivered-then-refunded order is a real, completed sale;
# the Returns & Refunds report below is where that money gets
# reconciled back out, not here.
_COUNTS_AS_SALE = Order.status.notin_((OrderStatus.PLACED, OrderStatus.CANCELLED))


def _low_stock_variants(db: Session, limit: int) -> list[LowStockVariantOut]:
    stmt = (
        select(ProductVariant, Product)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(
            ProductVariant.is_active.is_(True),
            ProductVariant.stock_qty > 0,
            ProductVariant.stock_qty <= Product.low_stock_threshold,
        )
        .order_by(ProductVariant.stock_qty)
        .limit(limit)
    )
    return [
        LowStockVariantOut(
            product_id=product.id, product_name=product.name, variant_id=variant.id,
            size=variant.size, color=variant.color, stock_qty=variant.stock_qty,
            low_stock_threshold=product.low_stock_threshold,
        )
        for variant, product in db.execute(stmt).all()
    ]


def get_staff_workload(db: Session, *, low_stock_limit: int = 8) -> StaffWorkloadOut:
    """F80 — the non-financial counterpart of the owner dashboard."""

    def count_orders(order_status: OrderStatus) -> int:
        return db.scalar(select(func.count()).select_from(Order).where(Order.status == order_status)) or 0

    pending_returns = db.scalar(
        select(func.count()).select_from(Return).where(Return.status == ReturnStatus.REQUESTED)
    ) or 0
    pending_reviews = db.scalar(
        select(func.count()).select_from(Review).where(Review.status == ReviewStatus.PENDING)
    ) or 0
    unread_messages = db.scalar(
        select(func.count()).select_from(ContactMessage).where(ContactMessage.is_read.is_(False))
    ) or 0
    out_of_stock = db.scalar(
        select(func.count())
        .select_from(ProductVariant)
        .where(ProductVariant.is_active.is_(True), ProductVariant.stock_qty <= 0)
    ) or 0
    return StaffWorkloadOut(
        to_pack_count=count_orders(OrderStatus.CONFIRMED),
        packed_count=count_orders(OrderStatus.PACKED),
        out_for_delivery_count=count_orders(OrderStatus.OUT_FOR_DELIVERY),
        in_transit_count=count_orders(OrderStatus.SHIPPED) + count_orders(OrderStatus.OUT_FOR_DELIVERY),
        pending_returns_count=pending_returns,
        pending_reviews_count=pending_reviews,
        unread_messages_count=unread_messages,
        out_of_stock_count=out_of_stock,
        low_stock_variants=_low_stock_variants(db, low_stock_limit),
    )


def get_dashboard_summary(db: Session, *, low_stock_limit: int = 20, top_products_limit: int = 5) -> DashboardSummaryOut:
    today_start, today_end = ist_today_utc_bounds()

    today_orders_count = db.execute(
        select(func.count())
        .select_from(Order)
        .where(Order.created_at >= today_start, Order.created_at < today_end, _COUNTS_AS_SALE)
    ).scalar_one()

    today_revenue = db.execute(
        select(func.coalesce(func.sum(Order.total), 0))
        .where(Order.created_at >= today_start, Order.created_at < today_end, _COUNTS_AS_SALE)
    ).scalar_one()

    pending_to_pack_count = db.execute(
        select(func.count()).select_from(Order).where(Order.status == OrderStatus.CONFIRMED)
    ).scalar_one()

    packed_count = db.execute(
        select(func.count()).select_from(Order).where(Order.status == OrderStatus.PACKED)
    ).scalar_one()
    in_transit_count = db.execute(
        select(func.count())
        .select_from(Order)
        .where(Order.status.in_([OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY]))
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
        .where(_COUNTS_AS_SALE)
        .group_by(Product.id, Product.name)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(top_products_limit)
    )
    top_products = [
        TopSellingProductOut(product_id=row.id, product_name=row.name, units_sold=int(row.units_sold), revenue=float(row.revenue))
        for row in db.execute(top_products_stmt).all()
    ]

    # --- F21: the redesigned Dashboard's real 7-day figures ---------------

    day_bounds = ist_last_n_days_utc_bounds(7)
    period_start = day_bounds[0][1]
    period_end = day_bounds[-1][2]
    period_length = period_end - period_start
    prev_period_start = period_start - period_length
    prev_period_end = period_start

    daily: list[DailyDashboardStatsOut] = []
    for ist_date, day_start, day_end in day_bounds:
        day_revenue = db.execute(
            select(func.coalesce(func.sum(Order.total), 0))
            .where(Order.created_at >= day_start, Order.created_at < day_end, _COUNTS_AS_SALE)
        ).scalar_one()
        day_orders = db.execute(
            select(func.count())
            .select_from(Order)
            .where(Order.created_at >= day_start, Order.created_at < day_end, _COUNTS_AS_SALE)
        ).scalar_one()
        day_new_customers = db.execute(
            select(func.count())
            .select_from(Customer)
            .where(Customer.created_at >= day_start, Customer.created_at < day_end, Customer.is_guest.is_(False))
        ).scalar_one()
        daily.append(
            DailyDashboardStatsOut(
                date=ist_date, revenue=float(day_revenue), orders=day_orders, new_customers=day_new_customers
            )
        )

    revenue_period = sum(d.revenue for d in daily)
    orders_period = sum(d.orders for d in daily)

    revenue_prev_period = db.execute(
        select(func.coalesce(func.sum(Order.total), 0))
        .where(Order.created_at >= prev_period_start, Order.created_at < prev_period_end, _COUNTS_AS_SALE)
    ).scalar_one()
    orders_prev_period = db.execute(
        select(func.count())
        .select_from(Order)
        .where(Order.created_at >= prev_period_start, Order.created_at < prev_period_end, _COUNTS_AS_SALE)
    ).scalar_one()

    # Delivered in the window, by when the status changed (the status log),
    # not by when the order was placed; an order that has since been
    # returned still counts as delivered when it was.
    delivered_period_count = db.execute(
        select(func.count(func.distinct(OrderStatusLog.order_id))).where(
            OrderStatusLog.status == OrderStatus.DELIVERED,
            OrderStatusLog.changed_at >= period_start,
            OrderStatusLog.changed_at < period_end,
        )
    ).scalar_one()

    cancelled_orders_period = db.execute(
        select(func.count())
        .select_from(Order)
        .where(
            Order.created_at >= period_start, Order.created_at < period_end, Order.status == OrderStatus.CANCELLED
        )
    ).scalar_one()
    cancelled_orders_prev_period = db.execute(
        select(func.count())
        .select_from(Order)
        .where(
            Order.created_at >= prev_period_start,
            Order.created_at < prev_period_end,
            Order.status == OrderStatus.CANCELLED,
        )
    ).scalar_one()

    # A genuinely real "live" number — distinct visitors with a real
    # timestamped page-visit event (analytics/models.py) in the last 30
    # minutes, not the fabricated "Users in last 30 minutes" widget many
    # dashboard templates show with no real session tracking behind it.
    active_visitors_last_30_min = db.execute(
        select(func.count(func.distinct(AnalyticsEvent.visitor_id))).where(
            AnalyticsEvent.event_type == AnalyticsEventType.VISIT,
            AnalyticsEvent.created_at >= utcnow() - timedelta(minutes=30),
        )
    ).scalar_one()

    # The reference dashboard's "Sales by Country" — this store only ships
    # within India, so there's no real multi-country data to show. A real
    # delivery-state breakdown is the honest equivalent for this business.
    sales_by_state_stmt = (
        select(
            Address.state,
            func.count(func.distinct(Order.id)).label("order_count"),
            func.coalesce(func.sum(Order.total), 0).label("revenue"),
        )
        .select_from(Order)
        .join(Address, Order.address_id == Address.id)
        .where(Order.created_at >= period_start, Order.created_at < period_end, _COUNTS_AS_SALE)
        .group_by(Address.state)
        .order_by(func.sum(Order.total).desc())
        .limit(5)
    )
    sales_by_state = [
        StateSalesOut(state=row.state, order_count=row.order_count, revenue=float(row.revenue))
        for row in db.execute(sales_by_state_stmt).all()
    ]

    recent_orders_stmt = select(Order).order_by(Order.created_at.desc()).limit(5)
    recent_orders = [
        RecentOrderOut(
            id=order.id,
            customer_name=orders_service.get_customer_display_name(db, order),
            created_at=order.created_at,
            status=order.status.value,
            total=float(order.total),
        )
        for order in db.execute(recent_orders_stmt).scalars().all()
    ]

    return DashboardSummaryOut(
        today_orders_count=today_orders_count,
        today_revenue=float(today_revenue),
        pending_to_pack_count=pending_to_pack_count,
        packed_count=packed_count,
        in_transit_count=in_transit_count,
        delivered_period_count=delivered_period_count,
        low_stock_variants=low_stock,
        top_selling_products=top_products,
        revenue_period=revenue_period,
        revenue_change_percent=percent_change(revenue_period, float(revenue_prev_period)),
        orders_period=orders_period,
        orders_change_percent=percent_change(orders_period, orders_prev_period),
        cancelled_orders_period=cancelled_orders_period,
        cancelled_orders_change_percent=percent_change(cancelled_orders_period, cancelled_orders_prev_period),
        active_visitors_last_30_min=active_visitors_last_30_min,
        daily=daily,
        sales_by_state=sales_by_state,
        recent_orders=recent_orders,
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
        .where(_COUNTS_AS_SALE)
        .order_by(Order.created_at.desc())
    )
    # `date_from`/`date_to` are calendar dates the owner picks meaning
    # "that IST day" — a pentest pass found this compared them against
    # raw UTC midnight instead, misfiling up to 5.5 hours of orders into
    # the wrong day's report (an order placed at 1am IST landed in
    # *yesterday's* report), the exact class of bug `ist_today_utc_bounds`
    # already exists to prevent for the dashboard above, just never
    # applied here. `ist_date_to_utc_bounds` also caps the upper bound at
    # `datetime.max` for `date_to=9999-12-31` instead of overflowing past
    # it, which a pentest pass found crashed this report (and its CSV/
    # XLSX exports) with a raw 500.
    if date_from is not None:
        start, _ = ist_date_to_utc_bounds(date_from)
        stmt = stmt.where(Order.created_at >= start)
    if date_to is not None:
        _, end = ist_date_to_utc_bounds(date_to)
        stmt = stmt.where(Order.created_at < end)
    if category_id is not None:
        stmt = stmt.where(Category.id == category_id)
    if product_id is not None:
        stmt = stmt.where(Product.id == product_id)
    return db.execute(stmt).all()


def _current_year_monthly_revenue(db: Session) -> list[MonthlyRevenueOut]:
    """F30 — the Reports redesign's "Revenue analytics" bar chart: real
    revenue per calendar month for the current year, the same `Order.
    total` the F21 dashboard's own daily revenue is built from (not the
    sales report's line-item revenue below, which excludes tax/shipping/
    discount). Months with no real orders yet show as a real 0, not
    omitted — a fresh year renders as a flat set of bars, not a gap."""
    year = (utcnow() + timedelta(hours=5, minutes=30)).year
    result = []
    for month in range(1, 13):
        start, _ = ist_date_to_utc_bounds(date(year, month, 1))
        end, _ = ist_date_to_utc_bounds(date(year + (month == 12), month % 12 + 1, 1))
        revenue = db.execute(select(func.coalesce(func.sum(Order.total), 0)).where(
            Order.created_at >= start, Order.created_at < end, _COUNTS_AS_SALE,
        )).scalar_one()
        result.append(MonthlyRevenueOut(month=f"{year}-{month:02d}", revenue=float(revenue)))
    return result


def _current_year_revenue_by_category(db: Session) -> list[CategorySalesOut]:
    """F30 — the Reports redesign's "Sales by category" donut, an honest
    adaptation of a reference dashboard's category legend (which named
    generic apparel categories this store doesn't sell) to this store's
    own real category tree."""
    year = (utcnow() + timedelta(hours=5, minutes=30)).year
    year_start, _ = ist_date_to_utc_bounds(date(year, 1, 1))
    year_end, _ = ist_date_to_utc_bounds(date(year + 1, 1, 1))
    stmt = (
        select(
            Category.id, Category.name,
            func.count(func.distinct(Order.id)),
            func.coalesce(func.sum(OrderItem.price_at_purchase * OrderItem.quantity), 0),
        )
        .select_from(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(ProductVariant, OrderItem.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .join(Category, Product.category_id == Category.id)
        .where(Order.created_at >= year_start, Order.created_at < year_end, _COUNTS_AS_SALE)
        .group_by(Category.id, Category.name)
        .order_by(func.sum(OrderItem.price_at_purchase * OrderItem.quantity).desc())
    )
    return [
        CategorySalesOut(category_id=cid, category_name=name, order_count=count, revenue=float(revenue))
        for cid, name, count, revenue in db.execute(stmt).all()
    ]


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
    total_revenue = sum(r.line_total for r in rows)
    total_orders = len({r.order_id for r in rows})
    average_order_value = total_revenue / total_orders if total_orders else 0.0

    # A real percent-change baseline only exists when the caller picked a
    # concrete, equal-length window to compare against its own immediately
    # preceding period — an unbounded "all time" report has no such
    # baseline, so the trend is `None` (see MonthlyRevenueOut's docstring
    # convention) rather than a misleading number.
    revenue_change_percent = orders_change_percent = average_order_value_change_percent = None
    if date_from is not None and date_to is not None:
        period_days = (date_to - date_from).days + 1
        prev_date_to = date_from - timedelta(days=1)
        prev_date_from = prev_date_to - timedelta(days=period_days - 1)
        prev_rows_raw = _sales_report_query(
            db, date_from=prev_date_from, date_to=prev_date_to, category_id=category_id, product_id=product_id
        )
        prev_revenue = sum(float(item.price_at_purchase) * item.quantity for _, item, _, _, _ in prev_rows_raw)
        prev_orders = len({order.id for order, _, _, _, _ in prev_rows_raw})
        prev_average_order_value = prev_revenue / prev_orders if prev_orders else 0.0
        revenue_change_percent = percent_change(total_revenue, prev_revenue)
        orders_change_percent = percent_change(total_orders, prev_orders)
        average_order_value_change_percent = percent_change(average_order_value, prev_average_order_value)

    return SalesReportOut(
        rows=rows,
        total_quantity=sum(r.quantity for r in rows),
        total_revenue=total_revenue,
        date_from=date_from,
        date_to=date_to,
        total_orders=total_orders,
        average_order_value=average_order_value,
        revenue_change_percent=revenue_change_percent,
        orders_change_percent=orders_change_percent,
        average_order_value_change_percent=average_order_value_change_percent,
        monthly_revenue=_current_year_monthly_revenue(db),
        revenue_by_category=_current_year_revenue_by_category(db),
    )


def render_sales_report_csv(report: SalesReportOut) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["order_id", "order_date", "order_status", "product_name", "category_name", "size", "color", "quantity", "unit_price", "line_total"]
    )
    for row in report.rows:
        # A pentest pass found product_name/category_name/size/color —
        # all staff-entered, no character restriction — written into
        # these cells raw: a product named `=1+1` (or worse, e.g.
        # `=cmd|'/c calc'!A1`) became a live formula the moment the
        # owner's own spreadsheet opened this export. Same
        # sanitize_export_cell defense products/csv_io.py's catalog
        # export already uses, now shared (app/core/export_safety.py).
        writer.writerow(
            [
                row.order_id, row.order_date.isoformat(), row.order_status,
                sanitize_export_cell(row.product_name), sanitize_export_cell(row.category_name),
                sanitize_export_cell(row.size), sanitize_export_cell(row.color),
                row.quantity, f"{row.unit_price:.2f}", f"{row.line_total:.2f}",
            ]
        )
    writer.writerow([])
    writer.writerow(["", "", "", "", "", "", "TOTAL", report.total_quantity, "", f"{report.total_revenue:.2f}"])
    return buffer.getvalue()


def _rows_to_xlsx(headers: list[str], rows: list[list], *, total_row: list | None = None) -> bytes:
    """Shared .xlsx writer for every export in this module — one bold
    header row, plain data rows, and an optional bold total row at the
    bottom (mirrors the blank-line-then-TOTAL-row shape the CSV renderers
    above already use). Datetimes are written as real values, not
    isoformat() strings — cells then sort/filter as actual Excel dates,
    which is the whole point of offering .xlsx over CSV here."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
    if total_row is not None:
        sheet.append([])
        sheet.append(total_row)
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def render_sales_report_xlsx(report: SalesReportOut) -> bytes:
    headers = [
        "order_id", "order_date", "order_status", "product_name", "category_name",
        "size", "color", "quantity", "unit_price", "line_total",
    ]
    rows = [
        [
            r.order_id, r.order_date, r.order_status,
            sanitize_export_cell(r.product_name), sanitize_export_cell(r.category_name),
            sanitize_export_cell(r.size), sanitize_export_cell(r.color),
            r.quantity, r.unit_price, r.line_total,
        ]
        for r in report.rows
    ]
    total_row = ["", "", "", "", "", "", "TOTAL", report.total_quantity, "", report.total_revenue]
    return _rows_to_xlsx(headers, rows, total_row=total_row)


def get_returns_report(
    db: Session, *, date_from: date | None = None, date_to: date | None = None
) -> ReturnsReportOut:
    """Master Plan WP22. Every return in the date range (filtered on
    `requested_at`, matching the sales report's own `Order.created_at`
    convention) — not only REFUNDED ones — so the reason breakdown covers
    the full request volume (a size_fit-heavy skew is an operational
    signal even before a return reaches resolution), while
    `refund_amount`/`refund_type` stay unset for anything not yet
    resolved. Refund amount calls returns/service.py::line_refund_amount
    directly — the exact same function resolve_return itself uses to
    decide what actually gets refunded — rather than reading a stored
    total (the `returns` table carries no amount column, by design, see
    its own models.py docstring) or re-deriving the math a second time
    here. A pentest pass found this used to duplicate that math instead
    of importing it, and had drifted out of sync twice already: first by
    omitting the coupon-discount subtraction entirely (overstating every
    refund on a discounted order by the coupon's share), then again by
    omitting GST once resolve_return started refunding it. Importing the
    one real implementation instead of a second copy closes both drifts
    at once and any future one the same way."""
    stmt = (
        select(Return, OrderItem, Order, ProductVariant, Product)
        .join(OrderItem, Return.order_item_id == OrderItem.id)
        .join(Order, Return.order_id == Order.id)
        .join(ProductVariant, OrderItem.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .order_by(Return.requested_at.desc())
    )
    # Same IST-vs-UTC fix as `_sales_report_query` above — see its own
    # comment for why.
    if date_from is not None:
        start, _ = ist_date_to_utc_bounds(date_from)
        stmt = stmt.where(Return.requested_at >= start)
    if date_to is not None:
        _, end = ist_date_to_utc_bounds(date_to)
        stmt = stmt.where(Return.requested_at < end)
    rows_raw = db.execute(stmt).all()

    rows: list[ReturnsReportRowOut] = []
    total_refunded = 0.0
    refunded_by_type: dict[str, float] = {}
    by_reason: dict[str, int] = {}
    for ret, item, order, variant, product in rows_raw:
        refund_amount = None
        if ret.status == ReturnStatus.REFUNDED:
            refund_amount = float(line_refund_amount(order, item))
            total_refunded += refund_amount
            if ret.refund_type is not None:
                key = ret.refund_type.value
                refunded_by_type[key] = refunded_by_type.get(key, 0.0) + refund_amount
        by_reason[ret.reason.value] = by_reason.get(ret.reason.value, 0) + 1
        rows.append(
            ReturnsReportRowOut(
                return_id=ret.id, order_id=ret.order_id, product_id=product.id, product_name=product.name,
                size=variant.size, color=variant.color, reason=ret.reason.value, status=ret.status.value,
                refund_type=ret.refund_type.value if ret.refund_type else None,
                refund_amount=refund_amount, requested_at=ret.requested_at, resolved_at=ret.resolved_at,
            )
        )

    return ReturnsReportOut(
        rows=rows,
        total_requests=len(rows),
        total_refunded_amount=round(total_refunded, 2),
        refunded_amount_by_type={k: round(v, 2) for k, v in refunded_by_type.items()},
        requests_by_reason=by_reason,
        date_from=date_from,
        date_to=date_to,
    )


def render_returns_report_csv(report: ReturnsReportOut) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["return_id", "order_id", "product_name", "size", "color", "reason", "status", "refund_type", "refund_amount", "requested_at", "resolved_at"]
    )
    for row in report.rows:
        # Same formula-injection defense as render_sales_report_csv above.
        writer.writerow(
            [
                row.return_id, row.order_id, sanitize_export_cell(row.product_name),
                sanitize_export_cell(row.size), sanitize_export_cell(row.color), row.reason, row.status,
                row.refund_type or "", f"{row.refund_amount:.2f}" if row.refund_amount is not None else "",
                row.requested_at.isoformat(), row.resolved_at.isoformat() if row.resolved_at else "",
            ]
        )
    writer.writerow([])
    writer.writerow(["", "", "", "", "", "", "", "TOTAL REFUNDED", f"{report.total_refunded_amount:.2f}", "", ""])
    return buffer.getvalue()


def render_returns_report_xlsx(report: ReturnsReportOut) -> bytes:
    headers = [
        "return_id", "order_id", "product_name", "size", "color", "reason", "status",
        "refund_type", "refund_amount", "requested_at", "resolved_at",
    ]
    rows = [
        [
            r.return_id, r.order_id, sanitize_export_cell(r.product_name),
            sanitize_export_cell(r.size), sanitize_export_cell(r.color), r.reason, r.status,
            r.refund_type or "", r.refund_amount, r.requested_at, r.resolved_at,
        ]
        for r in report.rows
    ]
    total_row = ["", "", "", "", "", "", "", "TOTAL REFUNDED", report.total_refunded_amount, "", ""]
    return _rows_to_xlsx(headers, rows, total_row=total_row)
