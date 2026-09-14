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
