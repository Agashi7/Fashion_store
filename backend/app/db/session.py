"""Engine/session factory.

One process, one PostgreSQL instance (see DECISIONS.md D-DB1) — per the
locked scale posture (Master Plan D5), there is no read-replica routing or
connection sharding here.
"""
from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

_engine_kwargs: dict[str, Any] = {"pool_pre_ping": True, "echo": settings.SQL_ECHO}
# SQLite (used only in tests) does not support pool_size/max_overflow.
if not settings.DATABASE_URL.startswith("sqlite"):
    _engine_kwargs["pool_size"] = settings.DB_POOL_SIZE
    _engine_kwargs["max_overflow"] = settings.DB_POOL_MAX_OVERFLOW
    _engine_kwargs["pool_timeout"] = 5
    _engine_kwargs["connect_args"] = {"connect_timeout": 5}

engine = create_engine(settings.DATABASE_URL, **_engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a request-scoped DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
