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


def normalize_coupon_code(code: str) -> str:
    """Codes are matched case-insensitively and ignoring surrounding
    whitespace — a shopper typing `festive10 ` must reach `FESTIVE10`. New
    codes are stored normalized; lookups also compare `UPPER(code)` so any
    coupon created before this rule (possibly mixed-case) still resolves."""
    return code.strip().upper()


def _coupon_by_code_stmt(code: str):
    return (
        select(Coupon)
        .where(func.upper(Coupon.code) == normalize_coupon_code(code))
        .order_by(Coupon.is_active.desc(), Coupon.created_at.desc())
    )


def find_coupon_by_code(db: Session, code: str) -> Coupon | None:
    return db.execute(_coupon_by_code_stmt(code)).scalars().first()


def create_coupon(db: Session, payload: CouponCreateIn) -> Coupon:
    if find_coupon_by_code(db, payload.code) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A coupon with this code already exists")
    data = payload.model_dump(exclude={"category_ids", "product_ids"})
    coupon = Coupon(**data)
    db.add(coupon)
    db.flush()
    for category_id in payload.category_ids:
        db.add(CouponScope(coupon_id=coupon.id, category_id=category_id))
    for product_id in payload.product_ids:
        db.add(CouponScope(coupon_id=coupon.id, product_id=product_id))
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(coupon)
    return coupon


def get_active_coupon_by_code(db: Session, code: str) -> Coupon | None:
    return db.execute(_coupon_by_code_stmt(code).where(Coupon.is_active.is_(True))).scalars().first()


def _scope_membership(db: Session, coupon: Coupon) -> tuple[set[str], set[str]] | None:
    """`None` means unscoped — every line is eligible. Otherwise the
    (category_ids, product_ids) a line must match at least one of."""
    scopes = db.execute(select(CouponScope).where(CouponScope.coupon_id == coupon.id)).scalars().all()
    if not scopes:
        return None
    return (
        {s.category_id for s in scopes if s.category_id},
        {s.product_id for s in scopes if s.product_id},
    )


def _is_eligible(line: ScopedCartLine, membership: tuple[set[str], set[str]] | None) -> bool:
    if membership is None:
        return True
    scoped_category_ids, scoped_product_ids = membership
    return line.product_id in scoped_product_ids or line.category_id in scoped_category_ids


def _eligible_subtotal(db: Session, coupon: Coupon, cart_lines: list[ScopedCartLine]) -> Decimal:
    membership = _scope_membership(db, coupon)
    eligible = [line for line in cart_lines if _is_eligible(line, membership)]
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
    coupon = db.execute(_coupon_by_code_stmt(code).with_for_update()).scalars().first()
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


def release_coupon_for_order(db: Session, order_id: str) -> bool:
    """A cancelled order never received its discount, so the redemption it
    consumed is given back: `used_count` goes down under the same coupon
    row lock `redeem_coupon` takes, and the redemption row is deleted so the
    shopper's per-user allowance and the coupon analytics (which join to
    non-cancelled outcomes only) no longer count it. Without this a
    place-then-cancel loop permanently exhausted any limited coupon.
    Does not commit. Safe to call for an order that used no coupon."""
    redemption = db.execute(
        select(CouponRedemption).where(CouponRedemption.order_id == order_id)
    ).scalars().first()
    if redemption is None:
        return False
    coupon = db.execute(
        select(Coupon).where(Coupon.id == redemption.coupon_id).with_for_update()
    ).scalar_one_or_none()
    if coupon is not None and coupon.used_count > 0:
        coupon.used_count -= 1
    db.delete(redemption)
    db.flush()
    return True


def apportion_discount_by_scope(
    db: Session, *, code: str, cart_lines: list[ScopedCartLine], discount_total: Decimal
) -> list[Decimal]:
    """Splits an already-computed `discount_total` (e.g. `validate_coupon`'s
    own `discount_amount`) across `cart_lines`, in the same order,
    proportional to each line's share of the coupon's own eligible
    subtotal — a line outside the coupon's scope gets 0. Used by
    `orders/service.py::place_order` to snapshot each `OrderItem`'s own
    share of the discount at placement (see that model field's own
    comment for why): a pentest pass found returns refunding a
    discounted line's full pre-discount price because nothing recorded
    what portion of the order-level discount that specific line
    actually absorbed.

    Takes `discount_total` as a parameter rather than re-deriving it via
    another `validate_coupon` call — the caller has always already
    validated the coupon once (the cart's own quote) by the time it
    needs a per-line split, and re-checking usage limits a second time
    here would be redundant, not more correct.
    """
    shares = [Decimal("0")] * len(cart_lines)
    if discount_total <= 0:
        return shares

    coupon = get_active_coupon_by_code(db, code)
    if coupon is None:
        return shares

    membership = _scope_membership(db, coupon)
    eligible_indices = [i for i, line in enumerate(cart_lines) if _is_eligible(line, membership)]
    eligible_subtotal = sum((cart_lines[i].line_total for i in eligible_indices), Decimal("0"))
    if eligible_subtotal <= 0:
        return shares

    allocated = Decimal("0")
    for position, i in enumerate(eligible_indices):
        if position == len(eligible_indices) - 1:
            shares[i] = discount_total - allocated  # last eligible line absorbs the rounding remainder
        else:
            shares[i] = _round(discount_total * cart_lines[i].line_total / eligible_subtotal)
            allocated += shares[i]
    return shares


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
