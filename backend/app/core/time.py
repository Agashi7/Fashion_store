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
from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
