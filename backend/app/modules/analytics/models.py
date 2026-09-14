"""Storefront analytics (F20) — absent from the original architecture,
like CMS's banners/pages (WP17's own note): the admin dashboard redesign
needed a real "Shop Visitor" / conversion-rate number, and this app had
no traffic tracking anywhere to back one.

A single append-only event log — a real page visit, or a real completed
order — rather than anything that fingerprints or identifies a person.
`visitor_id` is a random token the frontend generates once and keeps in
localStorage (lib/analytics/visitor-id.ts), the same shape as the guest
cart token (lib/cart/guest-token.ts) — never tied to a customer account,
no page content, referrer, or IP stored.
"""
import enum

from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPKMixin


class AnalyticsEventType(str, enum.Enum):
    VISIT = "visit"
    ORDER_PLACED = "order_placed"


class AnalyticsEvent(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "analytics_events"

    visitor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[AnalyticsEventType] = mapped_column(
        Enum(AnalyticsEventType, native_enum=False), nullable=False, index=True
    )
