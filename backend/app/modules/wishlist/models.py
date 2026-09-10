"""Wishlist — Reconciled Spec Module 1.8.

Ref: Master Plan WP16. "Absent from the original architecture" per the
spec's own note. One row per (customer, variant) — the unique constraint
both prevents duplicate saves and makes "add" naturally idempotent
(wishlist/service.py::add_to_wishlist upserts the notify flags rather
than raising on a repeat add).
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.db.mixins import UUID_LENGTH, UUIDPKMixin


class Wishlist(UUIDPKMixin, Base):
    __tablename__ = "wishlists"
    __table_args__ = (UniqueConstraint("customer_id", "variant_id", name="uq_wishlist_customer_variant"),)

    customer_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("customers.id"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("product_variants.id"), nullable=False, index=True
    )
    # "Can opt in to low-stock/discount alerts" (Module 1.8) — opt-in
    # means off by default; the shopper switches these on explicitly.
    notify_on_restock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notify_on_discount: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)
