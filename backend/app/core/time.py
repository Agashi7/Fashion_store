"""A single UTC-now helper used everywhere a timestamp is stored or compared.

Deliberately naive (no tzinfo): PostgreSQL (production) handles
timezone-aware `TIMESTAMPTZ` fine, but SQLite (the test database — see
tests/conftest.py) has no real timezone-aware datetime support and quietly
stores/returns naive values regardless of what's assigned. A tz-aware
value here would work fine against a live Postgres and then raise
"can't compare offset-naive and offset-aware datetimes" the moment a test
read it back from SQLite. Every value passed through this helper is UTC by
convention; never mix in local time.
"""
from datetime import UTC, date, datetime, timedelta, timezone

_IST = timezone(timedelta(hours=5, minutes=30))


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def ist_today_utc_bounds() -> tuple[datetime, datetime]:
    """Returns (start, end) of "today" in India Standard Time, expressed as
    naive UTC datetimes — the boundary every `created_at` column in this
    app is actually stored and compared in.

    Kovilpatti is IST (UTC+5:30); every timestamp in the DB is naive UTC
    (see `utcnow` above). "Today's orders" for the owner means the IST
    calendar day, not UTC's — using UTC midnight directly would misfile
    up to 5.5 hours of orders into the wrong day on the dashboard (Module
    8.1), most visibly for anything placed in the evening IST.
    """
    now_ist = datetime.now(UTC).astimezone(_IST)
    start_ist = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    end_ist = start_ist + timedelta(days=1)
    return (
        start_ist.astimezone(UTC).replace(tzinfo=None),
        end_ist.astimezone(UTC).replace(tzinfo=None),
    )


def ist_date_to_utc_bounds(d: date) -> tuple[datetime, datetime]:
    """Converts a single IST calendar date into (start, end) naive-UTC
    bounds — the same convention `ist_today_utc_bounds` already uses for
    "today", for a caller-supplied date instead. A pentest pass found
    reporting/service.py's own sales/returns report date_from/date_to
    filters used raw UTC midnight instead of this, misfiling anything
    placed in the evening IST into the wrong day's report — the exact
    class of bug `ist_today_utc_bounds` already existed to prevent for
    the dashboard, just never applied to a caller-supplied date range.

    Special-cases `date.max` (9999-12-31): the naive "+timedelta(days=1)"
    a caller would otherwise do to build an exclusive upper bound
    overflows past `datetime.max` for that date — a pentest pass found
    this crashed every report/export endpoint with a raw 500 given
    `date_to=9999-12-31`. Capping at `datetime.max` here instead keeps
    the bound a real, usable value.
    """
    start_ist = datetime.combine(d, datetime.min.time(), tzinfo=_IST)
    start_utc = datetime.min if d == date.min else start_ist.astimezone(UTC).replace(tzinfo=None)
    if d >= date.max:
        return start_utc, datetime.max
    end_utc = (start_ist + timedelta(days=1)).astimezone(UTC).replace(tzinfo=None)
    return start_utc, end_utc


def is_ist_daytime(*, start_hour: int = 9, end_hour: int = 21) -> bool:
    """F70 — a pentest pass found the abandoned-cart reminder's own beat
    schedule (`crontab(minute=0, hour="*/2")`, celery_app.py) fires at UTC
    hours that land at 1:30am and 3:30am IST — a promotional-adjacent
    WhatsApp message in the middle of the night. `start_hour`/`end_hour`
    are IST-local, end exclusive (default 9am-9pm)."""
    return start_hour <= datetime.now(UTC).astimezone(_IST).hour < end_hour


def to_naive_utc(dt: datetime) -> datetime:
    """Normalizes a datetime to naive UTC, the convention every value in
    this module follows. A pentest pass found cms/service.py comparing a
    tz-aware banner date (parsed by Pydantic from a client's ISO string
    ending in "Z") against a tz-naive one already loaded from the DB
    raised an unhandled "can't compare offset-naive and offset-aware
    datetimes" 500 on any partial banner update — pass both sides through
    this first. A naive input is assumed already UTC (this app's
    universal convention) and returned unchanged.
    """
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(UTC).replace(tzinfo=None)


def ist_last_n_days_utc_bounds(n: int) -> list[tuple[date, datetime, datetime]]:
    """F20 — the admin customer-overview daily series needs the same
    IST-calendar-day boundaries `ist_today_utc_bounds` uses for "today",
    just for each of the last `n` days. Oldest day first, today last."""
    today_start, _ = ist_today_utc_bounds()
    out = []
    for i in range(n - 1, -1, -1):
        day_start = today_start - timedelta(days=i)
        day_end = day_start + timedelta(days=1)
        ist_date = (day_start + timedelta(hours=5, minutes=30)).date()
        out.append((ist_date, day_start, day_end))
    return out
