"""Shared column mixins to keep model definitions consistent."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow

# str(uuid.uuid4()) is always exactly 36 characters. A fixed length matters
# beyond storage: SQL Server cannot build a primary-key/unique index on an
# unbounded NVARCHAR(max)/VARCHAR(max) column, which is what an un-lengthed
# SQLAlchemy String() becomes on the mssql dialect — this would work fine
# against SQLite in tests and then fail migrating onto real SQL Server.
UUID_LENGTH = 36


class UUIDPKMixin:
    """Surrogate UUID primary key, stored as a fixed-length string for
    cross-DB portability (SQL Server has no native UUID type that behaves
    identically to SQLite's)."""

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
