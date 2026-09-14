"""Storefront analytics (F20) — see models.py's own note on why this
module exists and what it deliberately doesn't track.
"""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.redis import get_redis
from app.core.time import ist_last_n_days_utc_bounds
from app.modules.analytics.models import AnalyticsEvent, AnalyticsEventType
from app.modules.analytics.schemas import CustomerOverviewOut, DailyCustomerStatsOut
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderStatus

_RATE_PREFIX = "analytics_rate:"
_MAX_EVENTS_PER_VISITOR_PER_WINDOW = 20
_RATE_LIMIT_WINDOW_SECONDS = 3600  # 1 hour

_NON_CANCELLED = Order.status != OrderStatus.CANCELLED


def _percent_change(current: int, previous: int) -> float | None:
    """The KPI cards' own "↑14.4%" — real period-over-period change, not
    a fabricated number. `None` (not 0%/100%) when there's no real
    baseline to compare against, since both would misrepresent "no
    data" as "no change" or "infinite growth"."""
    if previous == 0:
        return None if current == 0 else 100.0
    return round(100 * (current - previous) / previous, 1)


def _check_and_bump_rate_limit(visitor_id: str) -> None:
    """The frontend already pings at most once per browser session (see
    lib/analytics/track.ts) — this is just a defense-in-depth abuse guard
    on a public, unauthenticated write endpoint, same shape as the OTP
    and contact-form rate limits."""
    r = get_redis()
    key = f"{_RATE_PREFIX}{visitor_id}"
    count = r.incr(key)
    if count == 1:
        r.expire(key, _RATE_LIMIT_WINDOW_SECONDS)
    if count > _MAX_EVENTS_PER_VISITOR_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many events from this visitor.")


def record_event(db: Session, *, visitor_id: str, event_type: AnalyticsEventType) -> None:
    _check_and_bump_rate_limit(visitor_id)
    db.add(AnalyticsEvent(visitor_id=visitor_id, event_type=event_type))
    db.commit()


def get_customer_overview(db: Session, *, days: int = 7) -> CustomerOverviewOut:
    day_bounds = ist_last_n_days_utc_bounds(days)
    period_start = day_bounds[0][1]
    period_end = day_bounds[-1][2]

    total_customers = db.execute(select(func.count()).select_from(Customer)).scalar_one()

    # Customers who have placed 2+ non-cancelled orders, ever — computed
    # once rather than per day. A day's "repeat customers" are the ones
    # from this set who ordered *on* that day, not a same-day-only count.
    repeat_customer_ids_stmt = (
        select(Order.customer_id)
        .where(_NON_CANCELLED)
        .group_by(Order.customer_id)
        .having(func.count() >= 2)
    )
    repeat_customer_ids = {row[0] for row in db.execute(repeat_customer_ids_stmt).all()}

    daily: list[DailyCustomerStatsOut] = []
    for ist_date, day_start, day_end in day_bounds:
        new_customers = db.execute(
            select(func.count())
            .select_from(Customer)
            .where(Customer.created_at >= day_start, Customer.created_at < day_end, Customer.is_guest.is_(False))
        ).scalar_one()

        active_customer_ids_stmt = (
            select(Order.customer_id)
            .where(Order.created_at >= day_start, Order.created_at < day_end, _NON_CANCELLED)
            .distinct()
        )
        active_customer_ids = {row[0] for row in db.execute(active_customer_ids_stmt).all()}

        visitors = db.execute(
            select(func.count(func.distinct(AnalyticsEvent.visitor_id))).where(
                AnalyticsEvent.event_type == AnalyticsEventType.VISIT,
                AnalyticsEvent.created_at >= day_start,
                AnalyticsEvent.created_at < day_end,
            )
        ).scalar_one()

        daily.append(
            DailyCustomerStatsOut(
                date=ist_date,
                new_customers=new_customers,
                active_customers=len(active_customer_ids),
                repeat_customers=len(active_customer_ids & repeat_customer_ids),
                visitors=visitors,
            )
        )

    new_customers_period = sum(d.new_customers for d in daily)

    unique_visitors_period = db.execute(
        select(func.count(func.distinct(AnalyticsEvent.visitor_id))).where(
            AnalyticsEvent.event_type == AnalyticsEventType.VISIT,
            AnalyticsEvent.created_at >= period_start,
            AnalyticsEvent.created_at < period_end,
        )
    ).scalar_one()

    converted_visitors_period = db.execute(
        select(func.count(func.distinct(AnalyticsEvent.visitor_id))).where(
            AnalyticsEvent.event_type == AnalyticsEventType.ORDER_PLACED,
            AnalyticsEvent.created_at >= period_start,
            AnalyticsEvent.created_at < period_end,
        )
    ).scalar_one()

    conversion_rate_period = (
        round(100 * converted_visitors_period / unique_visitors_period, 1) if unique_visitors_period > 0 else 0.0
    )

    # The immediately-preceding period of the same length, for the KPI
    # cards' own real "↑14.4% Last 7 days" — never a made-up percentage.
    period_length = period_end - period_start
    prev_period_start = period_start - period_length
    prev_period_end = period_start

    total_customers_before_period = db.execute(
        select(func.count()).select_from(Customer).where(Customer.created_at < period_start)
    ).scalar_one()

    new_customers_prev_period = db.execute(
        select(func.count())
        .select_from(Customer)
        .where(
            Customer.created_at >= prev_period_start,
            Customer.created_at < prev_period_end,
            Customer.is_guest.is_(False),
        )
    ).scalar_one()

    unique_visitors_prev_period = db.execute(
        select(func.count(func.distinct(AnalyticsEvent.visitor_id))).where(
            AnalyticsEvent.event_type == AnalyticsEventType.VISIT,
            AnalyticsEvent.created_at >= prev_period_start,
            AnalyticsEvent.created_at < prev_period_end,
        )
    ).scalar_one()

    return CustomerOverviewOut(
        total_customers=total_customers,
        new_customers_period=new_customers_period,
        unique_visitors_period=unique_visitors_period,
        conversion_rate_period=conversion_rate_period,
        daily=daily,
        # "Growth since the period started" — the running total compared
        # to what it was before this window, not two independent totals.
        total_customers_change_percent=_percent_change(total_customers, total_customers_before_period),
        new_customers_change_percent=_percent_change(new_customers_period, new_customers_prev_period),
        unique_visitors_change_percent=_percent_change(unique_visitors_period, unique_visitors_prev_period),
    )
