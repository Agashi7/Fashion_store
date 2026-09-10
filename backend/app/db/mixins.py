"""Shared column mixins to keep model definitions consistent."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow

# str(uuid.uuid4()) is always exactly 36 characters. PostgreSQL has a
# native UUID type, but this stays a fixed-length string deliberately: the
# test suite runs against SQLite (see tests/conftest.py), which has no
# native UUID type, so a Postgres-only column type would pass in production
# and silently fall back to something else — or fail outright — in tests.
# A plain, fixed-length VARCHAR(36) primary key indexes fine on both.
UUID_LENGTH = 36


class UUIDPKMixin:
    """Surrogate UUID primary key, stored as a fixed-length string for
    cross-DB portability between PostgreSQL (production) and SQLite
    (tests) — see the UUID_LENGTH comment above."""

    id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), primary_key=True, default=lambda: str(uuid.uuid4())
    )


class TimestampMixin:
    # Naive UTC — see app.core.time.utcnow for why.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)


class UpdatedAtMixin:
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), default=utcnow, onupdate=utcnow, nullable=False
    )
