"""Content & Marketing (Storefront) — Reconciled Spec Module 7.1/7.2.

Ref: Master Plan WP17. Both tables are "absent from the original
architecture" per the spec's own note.

Banner scheduling needs no cron: `list_active_banners` (cms/service.py)
just filters `start_date <= now <= end_date` at read time, exactly as
the spec's Technical Implementation note describes ("a simple date-range
filter read at render time").
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UpdatedAtMixin, UUIDPKMixin


class Banner(UUIDPKMixin, Base):
    __tablename__ = "banners"

    image_url: Mapped[str] = mapped_column(String(500), nullable=False)
    link_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CmsPage(UUIDPKMixin, UpdatedAtMixin, Base):
    """Static policy pages (Module 7.2) — About Us, Shipping Policy,
    Return Policy, Privacy Policy, Terms & Conditions, Contact Us — each
    just a row here identified by `slug`, not a hardcoded page per
    document. `title`/`content` follow the spec's own `_en`/`_ta` naming
    (not the bare-field/`_ta` convention app.core.i18n.localized()
    assumes elsewhere), so cms/service.py picks the display language
    with a small local helper instead of reusing that one."""

    __tablename__ = "cms_pages"

    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    title_en: Mapped[str] = mapped_column(String(200), nullable=False)
    title_ta: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content_en: Mapped[str] = mapped_column(Text, nullable=False)
    content_ta: Mapped[str | None] = mapped_column(Text, nullable=True)


class ContactMessage(UUIDPKMixin, TimestampMixin, Base):
    """F19 — the storefront's real Contact Us submission form. A plain
    inbox row, not routed anywhere automatically (no email/WhatsApp
    provider is wired to it) — staff read these from the admin Content
    section (`GET/PATCH/DELETE /contact/admin`), same "day-to-day content
    upkeep" access level as banners and policy pages."""

    __tablename__ = "contact_messages"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
