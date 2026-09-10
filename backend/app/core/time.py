"""A single UTC-now helper used everywhere a timestamp is stored or compared.

Deliberately naive (no tzinfo): SQL Server's DATETIME2 (via pyodbc) and
SQLite both round-trip naive datetimes reliably, but silently drop or
mishandle tzinfo differently across drivers. Storing timezone-aware values
here would work fine against SQLite in tests and then fail — comparing a
naive value read back from the DB against an aware `datetime.now(timezone
.utc)` — the first time it ran against real SQL Server. Every value passed
through this helper is UTC by convention; never mix in local time.
"""
from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
