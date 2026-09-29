"""Coupons & Discount Codes — Reconciled Spec Module 2.8.

`coupons` matches the consolidated schema's flat/percent fields;
`coupon_scopes` and `coupon_redemptions` are the schema additions the spec
itself calls out as needed (Resolution Notes §5): the original architecture
had a global `usage_limit` but nothing to enforce a per-user limit or a
category/product scope.
"""
import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class DiscountType(str, enum.Enum):
    FLAT = "flat"
    PERCENT = "percent"


class Coupon(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "coupons"

    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    discount_type: Mapped[DiscountType] = mapped_column(Enum(DiscountType, native_enum=False), nullable=False)
    value: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    min_order_value: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)  # total redemptions allowed, any customer
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CouponScope(UUIDPKMixin, Base):
    __tablename__ = "coupon_scopes"

    coupon_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("coupons.id"), nullable=False, index=True)
    category_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("categories.id"), nullable=True)
    product_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("products.id"), nullable=True)


class CouponRedemption(UUIDPKMixin, TimestampMixin, Base):
    """CPN-4's concurrency guard is `service.redeem_coupon`'s
    `SELECT ... FOR UPDATE` on the parent `Coupon` row (real row locking on
    PostgreSQL; a harmless no-op on SQLite's single-writer model used in
    tests), not a constraint on this table — `per_user_limit` can be >1, so
    a simple unique index on (coupon_id, customer_id) would be wrong."""

    __tablename__ = "coupon_redemptions"

    coupon_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("coupons.id"), nullable=False, index=True)
    customer_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=False, index=True
    )
    order_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("orders.id"), nullable=True, index=True
    )
