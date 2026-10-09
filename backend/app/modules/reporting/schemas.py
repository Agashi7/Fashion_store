from datetime import date, datetime

from pydantic import BaseModel


class LowStockVariantOut(BaseModel):
    product_id: str
    product_name: str
    variant_id: str
    size: str
    color: str
    stock_qty: int
    low_stock_threshold: int


class TopSellingProductOut(BaseModel):
    product_id: str
    product_name: str
    units_sold: int
    revenue: float


class DailyDashboardStatsOut(BaseModel):
    date: date
    revenue: float
    orders: int
    new_customers: int


class StateSalesOut(BaseModel):
    """F21 — the reference dashboard's "Sales by Country" tile, adapted
    honestly: this store ships only within India, so there's no real
    multi-country data anywhere. A real delivery-state breakdown is the
    equivalent that's actually true of this business."""

    state: str
    order_count: int
    revenue: float


class RecentOrderOut(BaseModel):
    id: str
    customer_name: str
    created_at: datetime
    status: str
    total: float


class DashboardSummaryOut(BaseModel):
    today_orders_count: int
    today_revenue: float
    pending_to_pack_count: int
    # The order pipeline the dashboard draws as a thread: Confirmed
    # (`pending_to_pack_count`) -> Packed -> In transit -> Delivered. The
    # first three are "right now" counts; delivered is a 7-day count, taken
    # from the status log so it is when the order was delivered, not placed.
    packed_count: int
    in_transit_count: int
    delivered_period_count: int
    low_stock_variants: list[LowStockVariantOut]
    top_selling_products: list[TopSellingProductOut]

    # F21 — the admin Dashboard redesign's real 7-day figures.
    revenue_period: float
    revenue_change_percent: float | None
    orders_period: int
    orders_change_percent: float | None
    cancelled_orders_period: int
    cancelled_orders_change_percent: float | None
    # A real live count (see analytics/service.py's `record_event`) —
    # distinct visitors with a page-visit event in the last 30 minutes.
    active_visitors_last_30_min: int
    daily: list[DailyDashboardStatsOut]
    sales_by_state: list[StateSalesOut]
    recent_orders: list[RecentOrderOut]


class SalesReportRowOut(BaseModel):
    order_id: str
    order_date: datetime
    order_status: str
    product_id: str
    product_name: str
    category_id: str
    category_name: str
    size: str
    color: str
    quantity: int
    unit_price: float
    line_total: float


class MonthlyRevenueOut(BaseModel):
    month: str  # "YYYY-MM"
    revenue: float


class CategorySalesOut(BaseModel):
    category_id: str
    category_name: str
    order_count: int
    revenue: float


class SalesReportOut(BaseModel):
    rows: list[SalesReportRowOut]
    total_quantity: int
    total_revenue: float
    date_from: date | None
    date_to: date | None

    # F30 — the Reports redesign's real KPI cards + charts.
    total_orders: int
    average_order_value: float
    # `None` — not a misleading 0%/100% — unless both `date_from` and
    # `date_to` are set, so there's a real, equal-length immediately
    # preceding period to compare against.
    revenue_change_percent: float | None
    orders_change_percent: float | None
    average_order_value_change_percent: float | None
    # Always the real current calendar year, independent of the active
    # date_from/date_to/category_id/product_id filters above — an
    # overview, same "stays independent of whatever narrows the table"
    # convention as every other admin KPI row this project has built.
    monthly_revenue: list[MonthlyRevenueOut]
    revenue_by_category: list[CategorySalesOut]


class ReturnsReportRowOut(BaseModel):
    return_id: str
    order_id: str
    product_id: str
    product_name: str
    size: str
    color: str
    reason: str
    status: str
    refund_type: str | None
    refund_amount: float | None
    requested_at: datetime
    resolved_at: datetime | None


class ReturnsReportOut(BaseModel):
    rows: list[ReturnsReportRowOut]
    total_requests: int
    total_refunded_amount: float
    refunded_amount_by_type: dict[str, float]
    requests_by_reason: dict[str, int]
    date_from: date | None
    date_to: date | None


class StaffWorkloadOut(BaseModel):
    """F80 — what a (non-owner) staff member can act on today. Strictly
    counts and stock levels: revenue stays owner-only (Module 13.1), so
    nothing here carries an amount."""

    to_pack_count: int
    packed_count: int
    out_for_delivery_count: int
    # Shipped plus out for delivery: everything currently with the courier.
    in_transit_count: int
    pending_returns_count: int
    pending_reviews_count: int
    unread_messages_count: int
    out_of_stock_count: int
    low_stock_variants: list[LowStockVariantOut]
