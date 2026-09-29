"""Customer & Identity — Reconciled Spec Module 5, plus the guest-checkout
adjustments from Resolution Note #2 (Master Plan D2, IDN-1/IDN-3).
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class Customer(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "customers"

    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # F17 — account page avatar. Same Cloudinary upload wrapper the
    # product image editor already uses (app/core/media.py); None means
    # the account page falls back to an initial on a colour circle,
    # never a stock photo standing in for a real person.
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # A guest is a real row created automatically at checkout from a phone
    # number (Resolution Note #2). OTP verification "claims" it — see IDN-3
    # and Open Question #10.
    is_guest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Distinct from `is_verified`, which register_email_password and
    # complete_google_signup also set True even though neither proves the
    # registrant controls the *phone* on the row (email/password takes an
    # arbitrary phone with no OTP step; Google OAuth verifies the email,
    # not the phone). Only `verify_otp`'s own `_get_or_create_customer`
    # call sets this — a pentest pass found an attacker could register
    # with a stranger's real number and opt that number into wishlist
    # restock/price alerts, turning the store's own WhatsApp Business
    # number into a spam vector against someone who never signed up.
    # wishlist/service.py::add_to_wishlist checks this before honouring
    # notify_on_restock/notify_on_discount.
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)

    preferred_language: Mapped[str] = mapped_column(String(2), default="en", nullable=False)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    # F70 — set only by whatsapp/service.py's inbound STOP/opt-out webhook
    # handler, deliberately distinct from `marketing_consent`: a pentest
    # pass found a customer who explicitly replied STOP still got
    # abandoned-cart reminders and wishlist restock/discount alerts,
    # because those were built (correctly, at the time) to key off the
    # shopper's own actions rather than `marketing_consent` — see
    # cart/service.py::send_abandoned_cart_reminders' own comment on why
    # it's "deliberately not gated on marketing_consent". A real STOP
    # reply means "stop messaging me on WhatsApp altogether", a strictly
    # broader ask than "stop sending me broadcasts" — this column is the
    # gate for that broader meaning, checked by every non-essential send
    # (the shopper-triggered ones above), never by order/refund status
    # updates the shopper still needs regardless of a marketing opt-out.
    whatsapp_opted_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)

    # Denormalised for fast reads; wallet_ledger (WP13) is the source of
    # truth and this column is kept in sync by that module's service layer.
    wallet_balance: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)


class Address(UUIDPKMixin, TimestampMixin, Base):
    """Module 2.5 — a dedicated `landmark` field because many addresses in
    and around Kovilpatti taluks are best located by a nearby landmark
    rather than a house/street number; printed on the shipping label
    (Module 4's packing-slip generation, WP08)."""

    __tablename__ = "addresses"

    customer_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(50), default="Home", nullable=False)
    line1: Mapped[str] = mapped_column(String(300), nullable=False)
    line2: Mapped[str | None] = mapped_column(String(300), nullable=True)
    landmark: Mapped[str | None] = mapped_column(String(200), nullable=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    pincode: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class OTPVerification(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "otp_verifications"

    phone: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
