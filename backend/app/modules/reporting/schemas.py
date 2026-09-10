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


class DashboardSummaryOut(BaseModel):
    today_orders_count: int
    today_revenue: float
    pending_to_pack_count: int
    low_stock_variants: list[LowStockVariantOut]
    top_selling_products: list[TopSellingProductOut]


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


class SalesReportOut(BaseModel):
    rows: list[SalesReportRowOut]
    total_quantity: int
    total_revenue: float
    date_from: date | None
    date_to: date | None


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
