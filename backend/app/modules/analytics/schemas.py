from datetime import date as date_type

from pydantic import BaseModel, Field

# A pentest pass found `visitor_id` accepted any string at all — a NUL
# byte or other control character reached Postgres as a raw, uncaught
# error (Postgres text columns reject embedded NULs outright), a 500
# instead of a clean validation error. The frontend only ever generates
# `crypto.randomUUID()` (lib/analytics/visitor-id.ts), so restricting to
# that shape costs nothing real and closes the rest of the input space.
_VISITOR_ID_PATTERN = r"^[A-Za-z0-9-]+$"


class VisitEventIn(BaseModel):
    visitor_id: str = Field(..., min_length=8, max_length=64, pattern=_VISITOR_ID_PATTERN)


class OrderEventIn(BaseModel):
    visitor_id: str = Field(..., min_length=8, max_length=64, pattern=_VISITOR_ID_PATTERN)
    # A pentest pass found this endpoint took the caller's word for it
    # that a conversion happened at all — no order backed it, so an
    # unlimited number of fabricated "conversions" could be POSTed with
    # nothing behind them, pushing the conversion rate past 100%.
    # Requiring a real order id (validated server-side in
    # service.py::record_order_placed) means a fake conversion now costs
    # an attacker a fake order in the same database the store owner
    # already watches, not a free POST.
    order_id: str = Field(..., min_length=36, max_length=36)


class DailyCustomerStatsOut(BaseModel):
    date: date_type
    new_customers: int
    active_customers: int
    repeat_customers: int
    visitors: int


class CustomerOverviewOut(BaseModel):
    total_customers: int
    new_customers_period: int
    unique_visitors_period: int
    conversion_rate_period: float  # percent, 0-100
    daily: list[DailyCustomerStatsOut]

    # F20c — real period-over-period change, the KPI cards' own "↑14.4%"
    # in the reference design. `None` means no baseline to compare
    # against (both periods were 0) rather than a misleading 0%/100%.
    total_customers_change_percent: float | None = None
    new_customers_change_percent: float | None = None
    unique_visitors_change_percent: float | None = None
