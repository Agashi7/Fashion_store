"""Storefront analytics (F20) — see models.py's own note on why this
module exists and what it deliberately doesn't track.
"""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.redis import get_redis
from app.core.stats import percent_change
from app.core.time import ist_last_n_days_utc_bounds
from app.modules.analytics.models import AnalyticsEvent, AnalyticsEventType
from app.modules.analytics.schemas import CustomerOverviewOut, DailyCustomerStatsOut
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderStatus

_RATE_PREFIX = "analytics_rate:"
_MAX_EVENTS_PER_VISITOR_PER_WINDOW = 20
# A pentest pass found the per-visitor limit above was the *only* guard —
# `visitor_id` is entirely caller-supplied, so rotating it on every
# request (trivial for a scripted attacker; the real frontend never
# does this) bypassed it completely. This second, coarser limit keyed
# on the request's own IP catches that: generous enough that a real
# shared IP (an office, a campus NAT) hitting the storefront hard in an
# hour won't trip it, but not so generous that rotating visitor_id
# behind one connection is still free.
_IP_RATE_PREFIX = "analytics_rate_ip:"
_MAX_EVENTS_PER_IP_PER_WINDOW = 100
_RATE_LIMIT_WINDOW_SECONDS = 3600  # 1 hour

_NON_CANCELLED = Order.status != OrderStatus.CANCELLED
# A conversion counts once the order has actually happened — CONFIRMED
# or further along the fulfillment pipeline. A COD-token-advance order
# (or a prepaid one still waiting on its webhook) sits at PLACED, still
# unpaid and not yet a real sale; CANCELLED never was one. Re-applied at
# *read* time in get_customer_overview below, not baked into the event
# row at write time — see AnalyticsEvent.order_id's own comment on why.
_NOT_YET_OR_NEVER_CONVERTED = (OrderStatus.PLACED, OrderStatus.CANCELLED)


def _bump_and_check(prefix: str, key: str, *, limit: int) -> int:
    """Returns the post-increment count for `prefix + key` within the
    current window. Uses `SET ... NX EX` to create the counter *with*
    its expiry in one atomic step before the first `INCR` — plain
    `INCR` then `EXPIRE` (this function's own previous shape, and the
    same shape the OTP/contact-form/staff-login limiters still use) left
    a window where a crash between the two calls left the counter
    permanently without a TTL, locking that key out forever."""
    r = get_redis()
    redis_key = f"{prefix}{key}"
    r.set(redis_key, 0, nx=True, ex=_RATE_LIMIT_WINDOW_SECONDS)
    return r.incr(redis_key)


def _check_and_bump_rate_limit(*, visitor_id: str, client_ip: str | None) -> None:
    """The frontend already pings at most once per browser session (see
    lib/analytics/track.ts) — this is just a defense-in-depth abuse guard
    on a public, unauthenticated write endpoint, same shape as the OTP
    and contact-form rate limits. `client_ip` is optional so this can
    still be called directly (unit tests, or any future internal caller)
    without needing a real HTTP request behind it — the per-visitor
    check alone still applies either way."""
    count = _bump_and_check(_RATE_PREFIX, visitor_id, limit=_MAX_EVENTS_PER_VISITOR_PER_WINDOW)
    if count > _MAX_EVENTS_PER_VISITOR_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many events from this visitor.")
    if client_ip:
        ip_count = _bump_and_check(_IP_RATE_PREFIX, client_ip, limit=_MAX_EVENTS_PER_IP_PER_WINDOW)
        if ip_count > _MAX_EVENTS_PER_IP_PER_WINDOW:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many events from this network.")


def record_visit(db: Session, *, visitor_id: str, client_ip: str | None = None) -> None:
    _check_and_bump_rate_limit(visitor_id=visitor_id, client_ip=client_ip)
    db.add(AnalyticsEvent(visitor_id=visitor_id, event_type=AnalyticsEventType.VISIT))
    db.commit()


def record_order_placed(db: Session, *, visitor_id: str, order_id: str, client_ip: str | None = None) -> None:
    """A pentest pass found the old version of this endpoint took the
    caller's word for it that a conversion happened — no order backed
    it, so an unlimited number of fabricated conversions could be
    recorded with nothing behind them. This requires a real order and
    is idempotent per order (the partial unique index on
    AnalyticsEvent.order_id, caught here via a SAVEPOINT the same way
    payments/service.py::handle_webhook_event's own webhook dedupe and
    settings/service.py::create_pincode's own race guard do) — a
    forged or replayed conversion now costs an attacker a real,
    single-use order id, not a free POST.

    Deliberately does NOT reject an order still sitting at PLACED
    (unpaid): the frontend fires this right after Razorpay's own
    client-side success callback, which can arrive before the webhook
    that actually confirms the order — rejecting here would silently
    drop real prepaid conversions to that race. get_customer_overview
    re-checks the order's current status at read time instead, so an
    order that never actually gets confirmed simply never counts,
    without this call needing to guess whether it will.
    """
    _check_and_bump_rate_limit(visitor_id=visitor_id, client_ip=client_ip)
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This order was cancelled")
    event = AnalyticsEvent(visitor_id=visitor_id, event_type=AnalyticsEventType.ORDER_PLACED, order_id=order_id)
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "This order's conversion has already been recorded")
    db.commit()


def get_customer_overview(db: Session, *, days: int = 7) -> CustomerOverviewOut:
    day_bounds = ist_last_n_days_utc_bounds(days)
    period_start = day_bounds[0][1]
    period_end = day_bounds[-1][2]

    # A pentest pass found this counted every Customer row, including
    # guest-checkout rows that never became a real account and accounts
    # anonymised by a DPDP deletion request (compliance/service.py::
    # anonymize_customer sets is_active=False) — both inflate "total
    # customers" with people who either never signed up or explicitly
    # asked to be forgotten. `new_customers` below already excludes
    # guests; this brings the running total in line with that same rule.
    _real_customer = (Customer.is_guest.is_(False), Customer.is_active.is_(True))
    total_customers = db.execute(select(func.count()).select_from(Customer).where(*_real_customer)).scalar_one()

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

    # Joined to Order (inner join) rather than trusting the event alone:
    # this re-checks each order's *current* status, not whatever it was
    # when the event got recorded — see AnalyticsEvent.order_id's own
    # comment. A pre-fix event with no order_id at all (order_id IS NULL)
    # can never match this join, so old fabricated rows stop counting
    # too, not just new ones.
    converted_visitors_period = db.execute(
        select(func.count(func.distinct(AnalyticsEvent.visitor_id)))
        .select_from(AnalyticsEvent)
        .join(Order, Order.id == AnalyticsEvent.order_id)
        .where(
            AnalyticsEvent.event_type == AnalyticsEventType.ORDER_PLACED,
            AnalyticsEvent.created_at >= period_start,
            AnalyticsEvent.created_at < period_end,
            Order.status.not_in(_NOT_YET_OR_NEVER_CONVERTED),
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
        select(func.count()).select_from(Customer).where(Customer.created_at < period_start, *_real_customer)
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
        total_customers_change_percent=percent_change(total_customers, total_customers_before_period),
        new_customers_change_percent=percent_change(new_customers_period, new_customers_prev_period),
        unique_visitors_change_percent=percent_change(unique_visitors_period, unique_visitors_prev_period),
    )
