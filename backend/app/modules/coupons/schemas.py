from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.coupons.models import DiscountType

# Bounds: a percent coupon over 100, a `per_user_limit` of 0 (which makes
# `count >= per_user_limit` true for everyone, silently bricking the coupon)
# and a zero/negative `usage_limit` were all accepted before.
MAX_COUPON_VALUE = 1_000_000


class CouponCreateIn(BaseModel):
    code: str = Field(..., min_length=3, max_length=50)
    discount_type: DiscountType
    value: float = Field(..., gt=0, le=MAX_COUPON_VALUE)
    min_order_value: float | None = Field(default=None, ge=0, le=MAX_COUPON_VALUE)
    expires_at: datetime | None = None
    usage_limit: int | None = Field(default=None, ge=1, le=10_000_000)
    per_user_limit: int = Field(default=1, ge=1, le=1000)
    is_active: bool = True
    category_ids: list[str] = Field(default_factory=list)
    product_ids: list[str] = Field(default_factory=list)

    @field_validator("code")
    @classmethod
    def _normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) < 3:
            raise ValueError("Coupon code must be at least 3 characters")
        return normalized

    @model_validator(mode="after")
    def _percent_at_most_100(self) -> "CouponCreateIn":
        if self.discount_type == DiscountType.PERCENT and self.value > 100:
            raise ValueError("A percentage discount cannot exceed 100")
        return self


class CouponUpdateIn(BaseModel):
    min_order_value: float | None = Field(default=None, ge=0, le=MAX_COUPON_VALUE)
    expires_at: datetime | None = None
    usage_limit: int | None = Field(default=None, ge=1, le=10_000_000)
    per_user_limit: int | None = Field(default=None, ge=1, le=1000)
    is_active: bool | None = None


class CouponOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    discount_type: DiscountType
    value: float
    min_order_value: float | None
    expires_at: datetime | None
    usage_limit: int | None
    per_user_limit: int
    used_count: int
    is_active: bool
    created_at: datetime


class CouponValidationResult(BaseModel):
    valid: bool
    reason: str | None = None
    discount_amount: float = 0.0
    coupon: CouponOut | None = None


class CouponRedemptionTrendPointOut(BaseModel):
    date: date
    redemptions: int


class CouponDiscountTypeBreakdownOut(BaseModel):
    discount_type: DiscountType
    redemptions: int


class TopCouponOut(BaseModel):
    code: str
    redemptions: int


class CouponAnalyticsOut(BaseModel):
    """F29 — an honest adaptation of a multi-platform reference's "Revenue
    Impact"/"Top Platform" KPIs and "Platform Distribution" donut to a
    single-storefront store with no platform concept: a real total
    discount given (summed from `Order.discount` on every order that
    actually redeemed a coupon), the single most-redeemed coupon, and
    redemptions broken down by discount type instead of by platform."""

    total_discount_given: float
    top_coupon: TopCouponOut | None
    redemption_trend: list[CouponRedemptionTrendPointOut]
    discount_type_breakdown: list[CouponDiscountTypeBreakdownOut]
