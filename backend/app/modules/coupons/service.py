"""Coupon validation and redemption — Reconciled Spec Module 2.8.

Rule IDs (Master Plan §8 priority test target — "coupon over-redemption
under concurrency"):
  CPN-1  expired coupon rejected with a specific reason
  CPN-2  minimum order value not met rejected with a specific reason
  CPN-3  per-user usage limit / category-product scope mismatch rejected
         with a specific reason
  CPN-4  the global usage_limit cannot be over-redeemed under concurrency

"Invalid/expired codes show a specific reason, not a generic error" (Module
2.8) is why `validate_coupon` returns a `reason` string instead of just a
boolean.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import ist_last_n_days_utc_bounds, utcnow
from app.modules.coupons.models import Coupon, CouponRedemption, CouponScope, DiscountType
from app.modules.coupons.schemas import (
    CouponAnalyticsOut,
    CouponCreateIn,
    CouponDiscountTypeBreakdownOut,
    CouponOut,
    CouponRedemptionTrendPointOut,
    CouponValidationResult,
    TopCouponOut,
)
from app.modules.orders.models import Order


@dataclass
class ScopedCartLine:
    product_id: str
    category_id: str
    line_total: Decimal


def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def create_coupon(db: Session, payload: CouponCreateIn) -> Coupon:
    if db.execute(select(Coupon).where(Coupon.code == payload.code)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "A coupon with this code already exists")
    data = payload.model_dump(exclude={"category_ids", "product_ids"})
    coupon = Coupon(**data)
    db.add(coupon)
    db.flush()
    for category_id in payload.category_ids:
        db.add(CouponScope(coupon_id=coupon.id, category_id=category_id))
    for product_id in payload.product_ids:
        db.add(CouponScope(coupon_id=coupon.id, product_id=product_id))
    db.commit()
    db.refresh(coupon)
    return coupon


def get_active_coupon_by_code(db: Session, code: str) -> Coupon | None:
    return db.execute(
        select(Coupon).where(Coupon.code == code, Coupon.is_active.is_(True))
    ).scalar_one_or_none()


def _eligible_subtotal(db: Session, coupon: Coupon, cart_lines: list[ScopedCartLine]) -> Decimal:
    scopes = db.execute(select(CouponScope).where(CouponScope.coupon_id == coupon.id)).scalars().all()
    if not scopes:
        return sum((line.line_total for line in cart_lines), Decimal("0"))

    scoped_category_ids = {s.category_id for s in scopes if s.category_id}
    scoped_product_ids = {s.product_id for s in scopes if s.product_id}
    eligible = [
        line
        for line in cart_lines
        if line.product_id in scoped_product_ids or line.category_id in scoped_category_ids
    ]
    return sum((line.line_total for line in eligible), Decimal("0"))


def validate_coupon(
    db: Session, *, code: str, customer_id: str | None, cart_lines: list[ScopedCartLine], subtotal: Decimal
) -> CouponValidationResult:
    coupon = get_active_coupon_by_code(db, code)
    if coupon is None:
        return CouponValidationResult(valid=False, reason="Coupon code not found")

    if coupon.expires_at is not None and coupon.expires_at < utcnow():
        return CouponValidationResult(valid=False, reason=f"This coupon expired on {coupon.expires_at:%d %b %Y}")  # CPN-1

    if coupon.min_order_value is not None and subtotal < Decimal(str(coupon.min_order_value)):
        return CouponValidationResult(
            valid=False, reason=f"Minimum order value of ₹{coupon.min_order_value} required"  # CPN-2
        )

    if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
        return CouponValidationResult(valid=False, reason="This coupon has reached its usage limit")

    if customer_id is not None:
        redemption_count = db.execute(
            select(func.count())
            .select_from(CouponRedemption)
            .where(CouponRedemption.coupon_id == coupon.id, CouponRedemption.customer_id == customer_id)
        ).scalar_one()
        if redemption_count >= coupon.per_user_limit:
            return CouponValidationResult(valid=False, reason="You have already used this coupon")  # CPN-3

    eligible_subtotal = _eligible_subtotal(db, coupon, cart_lines)
    if eligible_subtotal <= 0:
        return CouponValidationResult(
            valid=False, reason="This coupon doesn't apply to the items in your cart"  # CPN-3
        )

    if coupon.discount_type == DiscountType.PERCENT:
        discount = _round(eligible_subtotal * Decimal(str(coupon.value)) / Decimal(100))
    else:
        discount = min(_round(Decimal(str(coupon.value))), eligible_subtotal)

    return CouponValidationResult(valid=True, discount_amount=float(discount), coupon=CouponOut.model_validate(coupon))


def redeem_coupon(db: Session, *, code: str, customer_id: str, order_id: str, cart_lines: list[ScopedCartLine], subtotal: Decimal) -> CouponRedemption:
    """CPN-4: locks the coupon row (`FOR UPDATE`) before re-checking and
    incrementing `used_count`, so two requests racing to redeem the last
    remaining use of a limited coupon cannot both succeed — the second to
    acquire the lock re-reads `used_count` post-lock and is rejected.
    Called inside the same transaction as order placement (WP06, IDM-1);
    never call this outside that transaction."""
    coupon = db.execute(select(Coupon).where(Coupon.code == code).with_for_update()).scalar_one_or_none()
    if coupon is None or not coupon.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Coupon is no longer valid")

    validation = validate_coupon(db, code=code, customer_id=customer_id, cart_lines=cart_lines, subtotal=subtotal)
    if not validation.valid:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, validation.reason)

    coupon.used_count += 1
    redemption = CouponRedemption(coupon_id=coupon.id, customer_id=customer_id, order_id=order_id)
    db.add(redemption)
    db.flush()
    return redemption


def get_coupon_analytics(db: Session, *, trend_days: int = 7) -> CouponAnalyticsOut:
    """F29 — real figures behind the Coupons redesign's KPI row/charts:
    a genuine total discount given (joined to the real `Order.discount`
    each redemption's order actually carried, not a guessed percentage
    of face value), the single most-redeemed coupon, a real day-bucketed
    redemption trend (reusing the same IST-calendar-day boundaries the
    F20 customer overview and F21 dashboard trends use), and redemptions
    broken down by discount type in place of a platform breakdown this
    single-storefront store has no equivalent of."""
    total_discount_given = db.execute(
        select(func.coalesce(func.sum(Order.discount), 0))
        .select_from(CouponRedemption)
        .join(Order, Order.id == CouponRedemption.order_id)
    ).scalar_one()

    top_row = db.execute(
        select(Coupon.code, func.count(CouponRedemption.id).label("redemptions"))
        .join(CouponRedemption, CouponRedemption.coupon_id == Coupon.id)
        .group_by(Coupon.id, Coupon.code)
        .order_by(func.count(CouponRedemption.id).desc())
        .limit(1)
    ).first()
    top_coupon = TopCouponOut(code=top_row.code, redemptions=top_row.redemptions) if top_row else None

    trend: list[CouponRedemptionTrendPointOut] = []
    for ist_date, day_start, day_end in ist_last_n_days_utc_bounds(trend_days):
        count = db.execute(
            select(func.count())
            .select_from(CouponRedemption)
            .where(CouponRedemption.created_at >= day_start, CouponRedemption.created_at < day_end)
        ).scalar_one()
        trend.append(CouponRedemptionTrendPointOut(date=ist_date, redemptions=count))

    breakdown_rows = db.execute(
        select(Coupon.discount_type, func.count(CouponRedemption.id))
        .join(CouponRedemption, CouponRedemption.coupon_id == Coupon.id)
        .group_by(Coupon.discount_type)
    ).all()
    discount_type_breakdown = [
        CouponDiscountTypeBreakdownOut(discount_type=discount_type, redemptions=count)
        for discount_type, count in breakdown_rows
    ]

    return CouponAnalyticsOut(
        total_discount_given=float(total_discount_given),
        top_coupon=top_coupon,
        redemption_trend=trend,
        discount_type_breakdown=discount_type_breakdown,
    )
