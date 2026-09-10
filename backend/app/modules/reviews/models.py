"""Reviews & Trust — Reconciled Spec Module 6.

Per the spec's own note: "this entire module is absent from the original
architecture — no reviews table, no moderation endpoints, no reviews/
backend module existed." Ref: Master Plan WP15.

A review is tied to a specific *order item*, not just an account (Module
6.1) — the unique constraint on order_item_id is what makes a review
"verified purchase": one review per purchased line, and reviews/service.py
only lets it be created once that item's order has actually been
delivered.
"""
import enum
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.db.mixins import UUID_LENGTH, UUIDPKMixin


class FitFeedback(str, enum.Enum):
    RUNS_SMALL = "runs_small"
    TRUE_TO_SIZE = "true_to_size"
    RUNS_LARGE = "runs_large"


class ReviewStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Review(UUIDPKMixin, Base):
    __tablename__ = "reviews"
    # Bare name here, not pre-prefixed — the naming convention in
    # app/db/base.py adds the "ck_reviews_" prefix itself (see
    # store_settings.single_row -> ck_store_settings_single_row for the
    # established pattern); passing an already-prefixed name here would
    # double it.
    __table_args__ = (CheckConstraint("rating >= 1 AND rating <= 5", name="rating_range"),)

    order_item_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("order_items.id"), nullable=False, unique=True, index=True
    )
    customer_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("customers.id"), nullable=False, index=True)
    product_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("products.id"), nullable=False, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    review_text: Mapped[str] = mapped_column(Text, nullable=False)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Optional — Module 6.3 is a distinct trust signal from the star
    # rating/text, and not every reviewer wants to weigh in on fit.
    fit_feedback: Mapped[FitFeedback | None] = mapped_column(Enum(FitFeedback, native_enum=False), nullable=True)
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, native_enum=False), default=ReviewStatus.PENDING, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)
