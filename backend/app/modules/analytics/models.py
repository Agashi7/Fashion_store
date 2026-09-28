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

from sqlalchemy import Enum, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class AnalyticsEventType(str, enum.Enum):
    VISIT = "visit"
    ORDER_PLACED = "order_placed"


class AnalyticsEvent(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "analytics_events"
    __table_args__ = (
        # A pentest pass found `order_placed` events were recorded with no
        # link to a real order at all — anyone could POST an unlimited
        # number of fabricated "conversions" with no order behind them.
        # `order_id` (below) closes that; this partial unique index closes
        # the follow-on replay: the same real order_id submitted twice
        # (or the one legitimate ping firing twice) must not inflate the
        # count either. Partial (only where NOT NULL) since a VISIT event
        # never sets it. Same pattern as data_requests' own
        # "one PENDING per (customer, type)" index (C2).
        Index(
            "uq_analytics_events_order_id", "order_id", unique=True,
            postgresql_where=text("order_id IS NOT NULL"),
            sqlite_where=text("order_id IS NOT NULL"),
        ),
    )

    visitor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[AnalyticsEventType] = mapped_column(
        Enum(AnalyticsEventType, native_enum=False), nullable=False, index=True
    )
    # Only ever set for ORDER_PLACED — the real order this conversion
    # claims to be. `get_customer_overview` re-checks this order's
    # *current* status at read time (not a snapshot taken when the event
    # was recorded) rather than trusting the event alone: this is what
    # makes a still-unpaid COD-token-advance order not count yet, and an
    # order that's since been cancelled stop counting, without needing to
    # reject or rewrite the event itself either time.
    order_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=True)
