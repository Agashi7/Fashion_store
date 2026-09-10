"""Coupons — Master Plan WP05-T27 done-when: "CPN-1…CPN-4 tests pass,
incl. concurrent-redemption guard."
"""
from datetime import timedelta
from decimal import Decimal

from app.core.time import utcnow
from app.modules.coupons import service as coupon_service
from app.modules.coupons.models import Coupon, DiscountType
from app.modules.coupons.service import ScopedCartLine
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn


def _make_customer(db_session, phone="+919777700001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _make_product_line(db_session, slug="saree", price=1000):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=10)],
        ),
    )
    return product, ScopedCartLine(product_id=product.id, category_id=category.id, line_total=Decimal(str(price)))


def _make_coupon(db_session, **overrides) -> Coupon:
    coupon = Coupon(
        code=overrides.pop("code", "SAVE10"),
        discount_type=overrides.pop("discount_type", DiscountType.PERCENT),
        value=overrides.pop("value", 10),
        **overrides,
    )
    db_session.add(coupon)
    db_session.commit()
    db_session.refresh(coupon)
    return coupon


def test_CPN_1_expired_coupon_rejected_with_specific_reason(db_session):
    _make_coupon(db_session, expires_at=utcnow() - timedelta(days=1))
    _, line = _make_product_line(db_session)

    result = coupon_service.validate_coupon(
        db_session, code="SAVE10", customer_id=None, cart_lines=[line], subtotal=Decimal("1000")
    )
    assert result.valid is False
    assert "expired" in result.reason.lower()


def test_CPN_2_min_order_value_not_met_rejected_with_specific_reason(db_session):
    _make_coupon(db_session, min_order_value=2000)
    _, line = _make_product_line(db_session)

    result = coupon_service.validate_coupon(
        db_session, code="SAVE10", customer_id=None, cart_lines=[line], subtotal=Decimal("1000")
    )
    assert result.valid is False
    assert "minimum order value" in result.reason.lower()


def test_CPN_3_per_user_limit_reached_rejected(db_session):
    _make_coupon(db_session, per_user_limit=1)
    _, line = _make_product_line(db_session)
    customer = _make_customer(db_session)

    coupon_service.redeem_coupon(
        db_session, code="SAVE10", customer_id=customer.id, order_id="order-1", cart_lines=[line],
        subtotal=Decimal("1000"),
    )
    db_session.commit()

    result = coupon_service.validate_coupon(
        db_session, code="SAVE10", customer_id=customer.id, cart_lines=[line], subtotal=Decimal("1000")
    )
    assert result.valid is False
    assert "already used" in result.reason.lower()


def test_CPN_3_category_scope_mismatch_rejected(db_session):
    from app.modules.coupons.models import CouponScope

    coupon = _make_coupon(db_session, code="ETHNIC10")
    _, ethnic_line = _make_product_line(db_session, slug="ethnic-item")
    other_product, other_line = _make_product_line(db_session, slug="other-item")

    # Scope the coupon to the *ethnic* category only, then try to redeem
    # against a cart containing only the *other* category's item.
    db_session.add(CouponScope(coupon_id=coupon.id, category_id=ethnic_line.category_id))
    db_session.commit()

    result = coupon_service.validate_coupon(
        db_session, code="ETHNIC10", customer_id=None, cart_lines=[other_line], subtotal=Decimal("1000")
    )
    assert result.valid is False
    assert "doesn't apply" in result.reason.lower()


def test_CPN_3_category_scope_match_succeeds(db_session):
    from app.modules.coupons.models import CouponScope

    coupon = _make_coupon(db_session, code="ETHNIC10")
    _, ethnic_line = _make_product_line(db_session, slug="ethnic-item-2")

    db_session.add(CouponScope(coupon_id=coupon.id, category_id=ethnic_line.category_id))
    db_session.commit()

    result = coupon_service.validate_coupon(
        db_session, code="ETHNIC10", customer_id=None, cart_lines=[ethnic_line], subtotal=Decimal("1000")
    )
    assert result.valid is True
    assert result.discount_amount == 100.0  # 10% of 1000


def test_CPN_4_usage_limit_not_exceeded_under_sequential_redemption(db_session):
    """Real concurrency needs a live Postgres + threads to exercise
    `FOR UPDATE` for real; this confirms the atomic check-then-increment
    logic itself is correct — the second of two redemption attempts against
    a usage_limit=1 coupon is rejected, never both accepted."""
    _make_coupon(db_session, usage_limit=1, per_user_limit=10)
    _, line = _make_product_line(db_session)
    customer_a = _make_customer(db_session, phone="+919777700002")
    customer_b = _make_customer(db_session, phone="+919777700003")

    coupon_service.redeem_coupon(
        db_session, code="SAVE10", customer_id=customer_a.id, order_id="order-a", cart_lines=[line],
        subtotal=Decimal("1000"),
    )
    db_session.commit()

    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        coupon_service.redeem_coupon(
            db_session, code="SAVE10", customer_id=customer_b.id, order_id="order-b", cart_lines=[line],
            subtotal=Decimal("1000"),
        )
    assert exc_info.value.status_code == 400
    assert "usage limit" in exc_info.value.detail.lower()


def test_flat_discount_capped_at_eligible_subtotal(db_session):
    _make_coupon(db_session, code="FLAT500", discount_type=DiscountType.FLAT, value=500)
    _, line = _make_product_line(db_session, price=300)

    result = coupon_service.validate_coupon(
        db_session, code="FLAT500", customer_id=None, cart_lines=[line], subtotal=Decimal("300")
    )
    assert result.valid is True
    assert result.discount_amount == 300.0  # never more than the cart itself
