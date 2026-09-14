from datetime import date as date_type

from pydantic import BaseModel, Field


class VisitEventIn(BaseModel):
    visitor_id: str = Field(..., min_length=8, max_length=64)


class OrderEventIn(BaseModel):
    visitor_id: str = Field(..., min_length=8, max_length=64)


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
