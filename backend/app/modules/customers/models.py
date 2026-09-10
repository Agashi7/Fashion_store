"""Customer & Identity — Reconciled Spec Module 5, plus the guest-checkout
adjustments from Resolution Note #2 (Master Plan D2, IDN-1/IDN-3).
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPKMixin


class Customer(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "customers"

    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # A guest is a real row created automatically at checkout from a phone
    # number (Resolution Note #2). OTP verification "claims" it — see IDN-3
    # and Open Question #10.
    is_guest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    preferred_language: Mapped[str] = mapped_column(String(2), default="en", nullable=False)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)

    # Denormalised for fast reads; wallet_ledger (WP13) is the source of
    # truth and this column is kept in sync by that module's service layer.
    wallet_balance: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)


class OTPVerification(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "otp_verifications"

    phone: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
