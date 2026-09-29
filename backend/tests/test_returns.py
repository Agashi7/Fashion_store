"""Returns — Master Plan WP12: REV-1 (return window), REV-2 (no duplicate
active request), REV-3 (refund routing).
"""
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.modules.cart import service as cart_service
from app.modules.coupons import service as coupon_service
from app.modules.coupons.models import DiscountType
from app.modules.coupons.schemas import CouponCreateIn
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.payments.models import Payment, PaymentStatus
from app.modules.products import service as product_service
from app.modules.products.models import ProductVariant
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.returns import service as returns_service
from app.modules.returns.models import RefundType, ReturnReason, ReturnStatus
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn
from app.modules.staff.models import Staff, StaffRole
from app.modules.wallet.models import WalletLedger, WalletTransactionType


def _make_customer(db_session, phone="+919777700001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _make_staff_id(db_session, phone="+919777799001") -> str:
    staff = Staff(name="Returns Clerk", phone=phone, password_hash="x", role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff.id


def _seed_variant(db_session, price=1000, stock=5, slug="rtn", sku_suffix=""):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}{sku_suffix}", price=price, stock_qty=stock)],
        ),
    )
    return product.variants[0]


def _place_order(
    db_session, customer, *, delivery_method, pincode, variants_qty: list[tuple], price=1000, wallet_amount=0
):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    for variant, qty in variants_qty:
        cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method=delivery_method,
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
            wallet_amount=wallet_amount,
        ),
    )


def _give_wallet_balance(db_session, customer, amount) -> None:
    customer.wallet_balance = amount
    db_session.commit()


def _advance_to_delivered(db_session, order: Order) -> Order:
    """Walk a CONFIRMED order through the rest of the state machine."""
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    return order


def _place_order_with_coupon(
    db_session, customer, *, delivery_method, pincode, variants_qty: list[tuple], coupon_code: str
):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    for variant, qty in variants_qty:
        cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)
    cart_service.apply_coupon(db_session, cart, code=coupon_code, customer_id=customer.id)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method=delivery_method,
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def _expected_refund(order, item) -> float:
    """Independently re-expresses the tax-apportionment math
    returns/service.py::_line_refund_amount now applies (finding: GST
    was never refunded) — computed fresh from the order/item's own
    committed fields, not by calling the implementation itself, so this
    is a real check against the math rather than a tautology."""
    taxable = Decimal(str(item.price_at_purchase)) * item.quantity - Decimal(str(item.discount_amount))
    order_taxable = Decimal(str(order.subtotal)) - Decimal(str(order.discount))
    order_tax = Decimal(str(order.cgst_amount)) + Decimal(str(order.sgst_amount)) + Decimal(str(order.igst_amount))
    tax_share = (taxable / order_taxable * order_tax) if order_taxable > 0 else Decimal("0")
    return float(taxable + tax_share)


def test_cannot_request_return_before_delivered(db_session):
    customer = _make_customer(db_session)
    variant = _seed_variant(db_session, slug="rtn1")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629001", variants_qty=[(variant, 1)])
    assert order.status == OrderStatus.CONFIRMED

    with pytest.raises(HTTPException) as exc_info:
        returns_service.request_return(
            db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
            reason=ReturnReason.SIZE_FIT, photo_url=None,
        )
    assert exc_info.value.status_code == 400


def test_request_return_after_delivery_succeeds(db_session):
    customer = _make_customer(db_session, phone="+919777700002")
    variant = _seed_variant(db_session, slug="rtn2")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629002", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.DAMAGED, photo_url="https://example.com/photo.jpg",
    )
    assert ret.status == ReturnStatus.REQUESTED
    assert ret.photo_url == "https://example.com/photo.jpg"


def test_return_window_closed_rejects_request(db_session):
    """REV-1. `return_window_days` can no longer be set to 0 (a pentest
    pass found it had no lower bound either, alongside the missing
    upper bound this same round fixed) — the window is closed here by
    backdating delivery well past a genuinely minimal 1-day window
    instead."""
    from datetime import timedelta

    from app.core.time import utcnow
    from app.modules.orders.models import OrderStatusLog

    settings_service.update_settings(db_session, StoreSettingsUpdateIn(return_window_days=1))
    customer = _make_customer(db_session, phone="+919777700003")
    variant = _seed_variant(db_session, slug="rtn3")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629003", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)

    delivered_log = (
        db_session.query(OrderStatusLog)
        .filter_by(order_id=order.id, status=OrderStatus.DELIVERED)
        .one()
    )
    delivered_log.changed_at = utcnow() - timedelta(days=10)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        returns_service.request_return(
            db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
            reason=ReturnReason.SIZE_FIT, photo_url=None,
        )
    assert exc_info.value.status_code == 400
    assert "window" in exc_info.value.detail.lower()


def test_duplicate_active_return_request_conflicts(db_session):
    """REV-2."""
    customer = _make_customer(db_session, phone="+919777700004")
    variant = _seed_variant(db_session, slug="rtn4")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629004", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)

    returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.SIZE_FIT, photo_url=None,
    )
    with pytest.raises(HTTPException) as exc_info:
        returns_service.request_return(
            db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
            reason=ReturnReason.OTHER, photo_url=None,
        )
    assert exc_info.value.status_code == 409


def test_resolve_reject_marks_rejected(db_session):
    customer = _make_customer(db_session, phone="+919777700005")
    variant = _seed_variant(db_session, slug="rtn5")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629005", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.CHANGED_MIND, photo_url=None,
    )

    staff_id = _make_staff_id(db_session)
    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=False, refund_type=None, note="Outside policy", gateway=None, staff_id=staff_id
    )
    db_session.commit()
    assert updated.status == ReturnStatus.REJECTED
    assert refund_amount is None
    assert updated.resolution_note == "Outside policy"


def test_resolve_approve_cod_credits_wallet(db_session):
    """REV-3 + WP13: a COD order has no gateway-captured payment to refund,
    so approval credits the wallet instead — and now actually posts it,
    completing the path WP12 left open."""
    customer = _make_customer(db_session, phone="+919777700006")
    variant = _seed_variant(db_session, slug="rtn6", price=1000)
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629006", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.SIZE_FIT, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799002")
    balance_before = float(customer.wallet_balance)
    expected = _expected_refund(order, order.items[0])

    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(customer)

    assert updated.status == ReturnStatus.REFUNDED
    assert updated.refund_type == RefundType.STORE_CREDIT
    assert float(refund_amount) == expected
    assert float(customer.wallet_balance) == balance_before + expected

    entry = db_session.query(WalletLedger).filter_by(order_id=order.id).one()
    assert entry.type == WalletTransactionType.CREDIT
    assert entry.customer_id == customer.id
    assert entry.created_by_staff_id == staff_id


def test_resolve_approve_prepaid_refunds_via_gateway(db_session, fake_gateway):
    """REV-3: a prepaid, captured payment refunds through the gateway."""
    customer = _make_customer(db_session, phone="+919777700007")
    variant = _seed_variant(db_session, slug="rtn7", price=1000)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629007", variants_qty=[(variant, 1)]
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_test_123"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.WRONG_ITEM, photo_url=None,
    )

    staff_id = _make_staff_id(db_session, phone="+919777799003")
    expected = _expected_refund(order, order.items[0])
    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(payment)

    assert updated.status == ReturnStatus.REFUNDED
    assert updated.refund_type == RefundType.GATEWAY_REFUND
    assert float(refund_amount) == expected
    assert payment.status == PaymentStatus.REFUNDED  # the only item on the order
    assert len(fake_gateway.refunds) == 1
    assert fake_gateway.refunds[0].amount == int(round(float(refund_amount) * 100))


def test_partial_refund_leaves_payment_partially_refunded(db_session, fake_gateway):
    customer = _make_customer(db_session, phone="+919777700008")
    variant_a = _seed_variant(db_session, slug="rtn8a", price=1000)
    variant_b = _seed_variant(db_session, slug="rtn8b", price=500)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629008",
        variants_qty=[(variant_a, 1), (variant_b, 1)],
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_test_456"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    item_a = next(i for i in order.items if float(i.price_at_purchase) == 1000)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item_a.id,
        reason=ReturnReason.DAMAGED, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799004")
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(payment)

    assert payment.status == PaymentStatus.PARTIALLY_REFUNDED


def test_cannot_resolve_already_resolved_return(db_session):
    customer = _make_customer(db_session, phone="+919777700009")
    variant = _seed_variant(db_session, slug="rtn9")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629009", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799005")
    returns_service.resolve_return(
        db_session, ret.id, approve=False, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        returns_service.resolve_return(
            db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
        )
    assert exc_info.value.status_code == 409


def test_gateway_refund_without_captured_payment_400s(db_session, fake_gateway):
    customer = _make_customer(db_session, phone="+919777700010")
    variant = _seed_variant(db_session, slug="rtn10")
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629010", variants_qty=[(variant, 1)]
    )
    # Never confirm the payment — it stays PENDING.
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799006")
    with pytest.raises(HTTPException) as exc_info:
        returns_service.resolve_return(
            db_session, ret.id, approve=True, refund_type=RefundType.GATEWAY_REFUND, note=None,
            gateway=fake_gateway, staff_id=staff_id,
        )
    assert exc_info.value.status_code == 400


# --- HIGH (pentest): a discounted order must not refund the full ------------
# --- pre-discount price ------------------------------------------------------


def test_return_refund_excludes_coupon_discount(db_session):
    """The exploit as actually run: a Rs 2000 order (2 x Rs 1000) with a
    flat Rs 400 coupon is paid at Rs 1696 (post-discount + GST) — the old
    code refunded the full Rs 2000 list price on return, a Rs 304 gain
    per cycle. The refund must now reflect what was actually paid for
    this line."""
    customer = _make_customer(db_session, phone="+919777700011")
    variant = _seed_variant(db_session, slug="rtn11", price=1000, stock=5)
    coupon_service.create_coupon(
        db_session, CouponCreateIn(code="RTN-FLAT400", discount_type=DiscountType.FLAT, value=400, per_user_limit=5)
    )

    order = _place_order_with_coupon(
        db_session, customer, delivery_method="cod", pincode="629011",
        variants_qty=[(variant, 2)], coupon_code="RTN-FLAT400",
    )
    order = _advance_to_delivered(db_session, order)

    item = order.items[0]
    assert float(item.price_at_purchase) * item.quantity == 2000.0
    assert float(item.discount_amount) == 400.0  # the whole coupon, one line, one order

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799011")
    expected = _expected_refund(order, item)
    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )

    assert float(refund_amount) == expected  # (2000 list - 400 coupon) + this line's own share of GST
    assert expected < 2000.0  # never the full pre-discount 2000, even after including tax
    # The only line on the order — its own refund (post-discount + its
    # full share of GST) equals the order's own total exactly.
    assert float(refund_amount) == float(order.total)


def test_return_refund_splits_discount_proportionally_across_lines(db_session):
    """Two different-priced lines under one flat coupon: each line's
    share of the discount is proportional to its own share of the
    order subtotal, not split evenly or applied to just one line."""
    customer = _make_customer(db_session, phone="+919777700012")
    variant_a = _seed_variant(db_session, slug="rtn12a", price=1500, stock=5)
    variant_b = _seed_variant(db_session, slug="rtn12b", price=500, stock=5)
    coupon_service.create_coupon(
        db_session, CouponCreateIn(code="RTN-FLAT200", discount_type=DiscountType.FLAT, value=200, per_user_limit=5)
    )

    order = _place_order_with_coupon(
        db_session, customer, delivery_method="cod", pincode="629012",
        variants_qty=[(variant_a, 1), (variant_b, 1)], coupon_code="RTN-FLAT200",
    )
    order = _advance_to_delivered(db_session, order)

    item_a = next(i for i in order.items if float(i.price_at_purchase) == 1500)
    item_b = next(i for i in order.items if float(i.price_at_purchase) == 500)
    # subtotal 2000, discount 200: line A (1500/2000 share) = 150, line B (500/2000 share) = 50
    assert float(item_a.discount_amount) == 150.0
    assert float(item_b.discount_amount) == 50.0
    assert float(item_a.discount_amount) + float(item_b.discount_amount) == 200.0  # sums exactly to the coupon

    staff_id = _make_staff_id(db_session, phone="+919777799012")
    ret_a = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item_a.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    expected_a = _expected_refund(order, item_a)
    _, refund_a = returns_service.resolve_return(
        db_session, ret_a.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    assert float(refund_a) == expected_a  # (1500 - 150) + this line's own share of GST


def test_coupon_scoped_to_one_category_does_not_discount_the_other_lines_refund(db_session):
    """A coupon scoped to a specific category must not apportion any
    discount to a line outside that scope — that line's return refunds
    its full price, unaffected by a coupon it was never eligible for."""
    customer = _make_customer(db_session, phone="+919777700013")
    category = product_service.create_category(db_session, CategoryCreateIn(name="Scoped", slug="rtn13-scoped"))
    scoped_product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Scoped Item", slug="rtn13-scoped-item", category_id=category.id, base_price=1000,
            variants=[VariantIn(size="M", color="Red", sku="SKU-rtn13-scoped", price=1000, stock_qty=5)],
        ),
    )
    other_variant = _seed_variant(db_session, slug="rtn13other", price=1000, stock=5)

    coupon_service.create_coupon(
        db_session, CouponCreateIn(
            code="RTN-SCOPED50", discount_type=DiscountType.PERCENT, value=50, per_user_limit=5,
            category_ids=[category.id],
        )
    )

    order = _place_order_with_coupon(
        db_session, customer, delivery_method="cod", pincode="629013",
        variants_qty=[(scoped_product.variants[0], 1), (other_variant, 1)], coupon_code="RTN-SCOPED50",
    )
    order = _advance_to_delivered(db_session, order)

    scoped_item = next(i for i in order.items if i.variant_id == scoped_product.variants[0].id)
    other_item = next(i for i in order.items if i.variant_id == other_variant.id)
    assert float(scoped_item.discount_amount) == 500.0  # 50% of its own Rs 1000
    assert float(other_item.discount_amount) == 0.0  # out of scope, untouched

    staff_id = _make_staff_id(db_session, phone="+919777799013")
    ret_other = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=other_item.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    expected_other = _expected_refund(order, other_item)
    _, refund_other = returns_service.resolve_return(
        db_session, ret_other.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    assert float(refund_other) == expected_other  # full price (no discount) + this line's own share of GST


# --- RT1/RT2 pentest fixes: concurrent double-refund on the same item ------

def test_concurrent_duplicate_return_requests_do_not_both_succeed(db_session, monkeypatch):
    """A pentest pass found two return requests submitted at once (a
    double-tap is enough) could both pass the Python "does an active
    return already exist" check and both insert — proved live: a single
    Rs 1000 item got credited to a shopper's wallet *twice*. Simulated
    here by injecting a competing insert between this call's own
    existence check and its own insert, the exact interleaving two real
    concurrent requests would race into."""
    from app.modules.returns import service as returns_service_module

    customer = _make_customer(db_session, phone="+919777700020")
    variant = _seed_variant(db_session, slug="rtn20")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629020", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    item = order.items[0]

    real_select = returns_service_module.select
    calls = {"n": 0}

    def racing_select(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            # A concurrent request's own insert lands in between this
            # call's existence check and its own insert attempt.
            db_session.add(
                returns_service_module.Return(
                    order_id=order.id, order_item_id=item.id, reason=ReturnReason.OTHER
                )
            )
            db_session.flush()
        return real_select(*args, **kwargs)

    monkeypatch.setattr(returns_service_module, "select", racing_select)

    with pytest.raises(HTTPException) as exc_info:
        returns_service.request_return(
            db_session, order=order, customer_id=customer.id, order_item_id=item.id,
            reason=ReturnReason.DAMAGED, photo_url=None,
        )
    assert exc_info.value.status_code == 409

    active_count = (
        db_session.query(returns_service_module.Return)
        .filter_by(order_item_id=item.id)
        .filter(returns_service_module.Return.status.in_(returns_service_module._ACTIVE_RETURN_STATUSES))
        .count()
    )
    assert active_count == 1  # the race resolved to exactly one active return, not two


def test_a_rejected_return_does_not_block_a_new_request_for_the_same_item(db_session):
    """The partial unique index must only cover the active statuses —
    a shopper whose first request was rejected can still try again."""
    customer = _make_customer(db_session, phone="+919777700021")
    variant = _seed_variant(db_session, slug="rtn21")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629021", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    item = order.items[0]
    staff_id = _make_staff_id(db_session, phone="+919777799021")

    first = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    returns_service.resolve_return(
        db_session, first.id, approve=False, refund_type=None, note="not eligible",
        gateway=None, staff_id=staff_id,
    )
    db_session.commit()

    second = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.DAMAGED, photo_url=None,
    )
    assert second.id != first.id
    assert second.status == ReturnStatus.REQUESTED


def test_concurrent_approval_of_the_same_return_does_not_double_refund(db_session, fake_gateway, monkeypatch):
    """A pentest pass found `resolve_return` was a plain check-then-act
    with nothing serializing two concurrent approvals — a staff
    double-click, or two staff on the same queue, could both read status
    REQUESTED and both send the refund. Simulated here by having the
    row-lock query itself flip the row to REFUNDED (as a "concurrent"
    approval would, between two requests) before this call re-reads it."""
    customer = _make_customer(db_session, phone="+919777700022")
    variant = _seed_variant(db_session, slug="rtn22", price=1000)
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629022", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    item = order.items[0]
    staff_id = _make_staff_id(db_session, phone="+919777799022")

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.DAMAGED, photo_url=None,
    )

    from app.modules.returns import service as returns_service_module

    real_execute = db_session.execute
    calls = {"n": 0}

    def racing_execute(stmt, *args, **kwargs):
        calls["n"] += 1
        result = real_execute(stmt, *args, **kwargs)
        if calls["n"] == 1:
            # Simulates a concurrent approval having already committed
            # between this transaction acquiring the row lock and its
            # own status check — the row is REFUNDED by the time this
            # call actually looks at it. Real Postgres row locking would
            # make the second request *block* until the first commits,
            # then see this same state on its own re-read; this
            # simulates the outcome of that without spinning up real
            # concurrent connections.
            ret.status = returns_service_module.ReturnStatus.REFUNDED
            db_session.flush()
        return result

    monkeypatch.setattr(db_session, "execute", racing_execute)

    with pytest.raises(HTTPException) as exc_info:
        returns_service.resolve_return(
            db_session, ret.id, approve=True, refund_type=None, note=None,
            gateway=fake_gateway, staff_id=staff_id,
        )
    assert exc_info.value.status_code == 409
    assert len(fake_gateway.refunds) == 0  # never reached the gateway call a second time


# --- HIGH (pentest follow-up): wallet-paid orders couldn't be refunded --
# --- correctly ------------------------------------------------------------


def test_fully_wallet_covered_order_refunds_cleanly_via_wallet(db_session):
    """A pentest pass found a fully wallet-covered prepaid order
    (payment.amount == 0, never captured by the gateway at all) hit the
    "no captured gateway payment to refund" error under REV-3's own
    default (gateway_refund for any prepaid order) — forcing staff to
    notice and manually switch to store credit for what is actually a
    completely ordinary refund."""
    customer = _make_customer(db_session, phone="+919777700030")
    variant = _seed_variant(db_session, slug="rtn30", price=1000)
    _give_wallet_balance(db_session, customer, 2000)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629030",
        variants_qty=[(variant, 1)], wallet_amount=2000,
    )
    assert order.status == OrderStatus.CONFIRMED  # wallet covered it in full, no gateway step
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert float(payment.amount) == 0
    assert payment.razorpay_payment_id is None
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799030")
    balance_before = float(customer.wallet_balance)

    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(customer)

    assert updated.status == ReturnStatus.REFUNDED
    assert updated.refund_type == RefundType.STORE_CREDIT  # nothing to gateway-refund
    assert float(refund_amount) == float(order.total)
    assert float(customer.wallet_balance) == balance_before + float(order.total)


def test_partially_wallet_covered_order_splits_refund_between_gateway_and_wallet(db_session, fake_gateway):
    """A pentest pass found a *partly* wallet-covered order asked the
    gateway to refund more than it had ever actually captured — a
    550-line refund against a 750-captured payment tried to refund
    more than the payment had, which Razorpay rejects, surfacing as a
    misleading "gateway unreachable" 502 no retry could fix. The
    gateway portion must be capped at what it actually captured, and
    the shortfall — the customer's own wallet money — must go back to
    their wallet in the same resolution."""
    customer = _make_customer(db_session, phone="+919777700031")
    variant = _seed_variant(db_session, slug="rtn31", price=1000)
    _give_wallet_balance(db_session, customer, 300)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629031",
        variants_qty=[(variant, 1)], wallet_amount=300,
    )
    payable = float(order.total) - 300
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert float(payment.amount) == payable
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_test_partial_wallet"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799031")
    balance_before = float(customer.wallet_balance)  # 0 — fully spent at checkout

    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )
    db_session.refresh(customer)

    assert updated.status == ReturnStatus.REFUNDED
    assert updated.refund_type == RefundType.GATEWAY_REFUND  # a real gateway portion did happen
    assert float(refund_amount) == float(order.total)
    assert len(fake_gateway.refunds) == 1
    assert fake_gateway.refunds[0].amount == int(round(payable * 100))  # capped at what was captured
    # The wallet-paid portion (Rs 300) comes back to the wallet, on top
    # of whatever the gateway gave back — the customer is made whole
    # either way, and the wallet ends up exactly where it started.
    assert float(customer.wallet_balance) == balance_before + 300


# --- MEDIUM (pentest follow-up): an approved return never restocked ------
# --- inventory or ever moved the order to RETURNED ------------------------


def test_resolve_return_restocks_the_returned_item(db_session):
    """A pentest pass found an approved return never put the item back
    into sellable stock — every genuine return permanently shrank
    inventory, the same class of bug _restock_cancelled_order already
    closed for cancellations. Uses CHANGED_MIND — a reason where the item
    itself is presumed still sellable; see the F70 test right below for
    why a DAMAGED/WRONG_ITEM/QUALITY_ISSUE/OTHER return must not restock."""
    customer = _make_customer(db_session, phone="+919777700032")
    variant = _seed_variant(db_session, slug="rtn32", price=500, stock=5)
    order = _place_order(
        db_session, customer, delivery_method="cod", pincode="629032", variants_qty=[(variant, 2)]
    )
    db_session.refresh(variant)
    assert variant.stock_qty == 3  # 5 - 2
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.CHANGED_MIND, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799032")
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()

    variant = db_session.get(ProductVariant, variant.id)
    assert variant.stock_qty == 5  # fully restored


@pytest.mark.parametrize(
    "reason,customer_phone,staff_phone",
    [
        (ReturnReason.DAMAGED, "+919777700381", "+919777799381"),
        (ReturnReason.WRONG_ITEM, "+919777700382", "+919777799382"),
        (ReturnReason.QUALITY_ISSUE, "+919777700383", "+919777799383"),
        (ReturnReason.OTHER, "+919777700384", "+919777799384"),
    ],
)
def test_resolve_return_does_not_restock_a_damaged_or_wrong_item_return(
    db_session, reason, customer_phone, staff_phone
):
    """F70 — a pentest pass found _restock_returned_item ran for *every*
    approved return regardless of reason: a DAMAGED/QUALITY_ISSUE return
    put the defective item itself back into sellable stock for the next
    shopper, and a WRONG_ITEM return restocked the item the customer
    actually ordered (never shipped, so its stock was never wrong) while
    the item genuinely shipped to them stayed a unit short uncorrected."""
    customer = _make_customer(db_session, phone=customer_phone)
    variant = _seed_variant(db_session, slug=f"rtn-{reason.value}", price=500, stock=5)
    order = _place_order(
        db_session, customer, delivery_method="cod", pincode="629037", variants_qty=[(variant, 2)]
    )
    db_session.refresh(variant)
    assert variant.stock_qty == 3  # 5 - 2
    order = _advance_to_delivered(db_session, order)
    staff_id = _make_staff_id(db_session, phone=staff_phone)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=reason, photo_url=None,
    )
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()

    variant = db_session.get(ProductVariant, variant.id)
    assert variant.stock_qty == 3  # unchanged — approved but not restocked


def test_order_moves_to_returned_once_every_item_is_refunded(db_session):
    """A pentest pass found a fully-returned order stayed DELIVERED
    forever — nothing ever drove it to the terminal RETURNED status the
    state machine already defines."""
    customer = _make_customer(db_session, phone="+919777700033")
    variant = _seed_variant(db_session, slug="rtn33", price=500)
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629033", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799033")
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(order)
    assert order.status == OrderStatus.RETURNED


def test_order_stays_delivered_while_some_items_are_still_kept(db_session):
    """A partial return — one item back, another still with the
    customer — must not flip the whole order to RETURNED."""
    customer = _make_customer(db_session, phone="+919777700034")
    variant_a = _seed_variant(db_session, slug="rtn34a", price=500)
    variant_b = _seed_variant(db_session, slug="rtn34b", price=300)
    order = _place_order(
        db_session, customer, delivery_method="cod", pincode="629034",
        variants_qty=[(variant_a, 1), (variant_b, 1)],
    )
    order = _advance_to_delivered(db_session, order)
    item_a = next(i for i in order.items if i.variant_id == variant_a.id)
    item_b = next(i for i in order.items if i.variant_id == variant_b.id)
    staff_id = _make_staff_id(db_session, phone="+919777799034")

    ret_a = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item_a.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    returns_service.resolve_return(
        db_session, ret_a.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(order)
    assert order.status == OrderStatus.DELIVERED  # item_b was never returned

    ret_b = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item_b.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    returns_service.resolve_return(
        db_session, ret_b.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(order)
    assert order.status == OrderStatus.RETURNED  # now both items are accounted for


# --- MEDIUM (pentest follow-up): a refund could be paid twice on a ------
# --- commit failure right after the real payout, with no trail to --------
# --- reconcile it either ---------------------------------------------------


def test_gateway_refund_id_is_recorded_for_reconciliation(db_session, fake_gateway):
    customer = _make_customer(db_session, phone="+919777700035")
    variant = _seed_variant(db_session, slug="rtn35", price=1000)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629035", variants_qty=[(variant, 1)]
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_test_recon"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799035")
    updated, _ = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )

    assert updated.gateway_refund_id is not None
    assert updated.gateway_refund_id == fake_gateway.refunds[0].gateway_refund_id


def test_gateway_refund_is_durable_even_without_the_callers_own_commit(db_session, fake_gateway):
    """A pentest pass found the gateway refund call happened before any
    commit, relying entirely on the caller's own later commit (paired
    with its audit-log write, per RBAC-3) to make the refund durable —
    a failure in that later step rolled the return back to REQUESTED
    with the money already sent, and a retry then sent a second real
    refund. The gateway-refund path must commit itself immediately, so
    a return already resolved this way can never be resolved — and
    re-refunded — a second time, regardless of what the caller does
    afterward."""
    customer = _make_customer(db_session, phone="+919777700036")
    variant = _seed_variant(db_session, slug="rtn36", price=1000)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629036", variants_qty=[(variant, 1)]
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_test_durable"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799036")

    updated, _ = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )
    assert updated.status == ReturnStatus.REFUNDED
    assert len(fake_gateway.refunds) == 1

    # Simulates the caller's own later work (e.g. the audit-log write)
    # actually failing and rolling back — the real scenario the bug
    # needed. A rollback discards anything not yet committed; if the
    # refund's own status change relied on *this* commit like the rest
    # of resolve_return's writes do, it would revert to REQUESTED here
    # too, and the retry below would incorrectly succeed and send a
    # second real refund.
    db_session.rollback()

    with pytest.raises(HTTPException) as exc_info:
        returns_service.resolve_return(
            db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
        )
    assert exc_info.value.status_code == 409
    assert len(fake_gateway.refunds) == 1  # never sent a second real refund


def test_store_credit_resolution_still_lets_the_caller_control_the_commit(db_session):
    """The other half of the same fix: a pure store-credit resolution
    has no external side effect to protect against a duplicate of, so
    it must keep the original contract — resolve_return doesn't commit
    for it, the caller does, same as a rejection."""
    customer = _make_customer(db_session, phone="+919777700037")
    variant = _seed_variant(db_session, slug="rtn37", price=500)
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629037", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799037")

    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.rollback()

    db_session.refresh(ret)
    assert ret.status == ReturnStatus.REQUESTED  # never committed — the rollback undid it
    assert db_session.query(WalletLedger).filter_by(order_id=order.id).count() == 0


# --- LOW (pentest follow-up): GST was never refunded ---------------------


def test_refund_amount_includes_gst(db_session):
    """A pentest pass found only the pre-tax price was ever refunded —
    a shopper who paid price + GST got back only the pre-tax price."""
    customer = _make_customer(db_session, phone="+919777700038")
    variant = _seed_variant(db_session, slug="rtn38", price=1000)
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629038", variants_qty=[(variant, 1)])
    assert float(order.total) > 1000.0  # real GST was actually charged on top
    order = _advance_to_delivered(db_session, order)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919777799038")
    _, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    assert float(refund_amount) == float(order.total)  # the only line — full tax-inclusive amount


# --- LOW (pentest follow-up): a mixed-channel refund could mark the -----
# --- gateway payment fully refunded when most of it still wasn't ---------


def test_mixed_refund_types_leave_payment_partially_refunded(db_session, fake_gateway):
    """A pentest pass found this counted *any* REFUNDED return toward
    "the gateway payment is now fully refunded," including one
    explicitly resolved via store credit — money that never touched
    the gateway payment at all. Payment.status must stay
    PARTIALLY_REFUNDED until every item whose money actually came from
    the gateway has had its own gateway refund issued."""
    customer = _make_customer(db_session, phone="+919777700039")
    variant_a = _seed_variant(db_session, slug="rtn39a", price=1000)
    variant_b = _seed_variant(db_session, slug="rtn39b", price=500)
    order = _place_order(
        db_session, customer, delivery_method="prepaid", pincode="629039",
        variants_qty=[(variant_a, 1), (variant_b, 1)],
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_test_mixed"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    db_session.commit()
    order = _advance_to_delivered(db_session, order)

    item_a = next(i for i in order.items if float(i.price_at_purchase) == 1000)
    item_b = next(i for i in order.items if float(i.price_at_purchase) == 500)
    staff_id = _make_staff_id(db_session, phone="+919777799039")

    # item_b (store credit) resolves *first* — the order that actually
    # exercises the bug: the buggy code's "already refunded" check ran
    # only when resolving a *later* gateway-refund return, and needs an
    # earlier store-credit return already sitting REFUNDED to wrongly
    # count.
    ret_b = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item_b.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    updated_b, _ = returns_service.resolve_return(
        db_session, ret_b.id, approve=True, refund_type=RefundType.STORE_CREDIT, note=None,
        gateway=fake_gateway, staff_id=staff_id,
    )
    assert updated_b.refund_type == RefundType.STORE_CREDIT
    db_session.commit()

    ret_a = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item_a.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    updated_a, _ = returns_service.resolve_return(
        db_session, ret_a.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )
    assert updated_a.refund_type == RefundType.GATEWAY_REFUND
    db_session.commit()

    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    # item_b's money never came out of the gateway — the payment is NOT
    # fully refunded, even though every item on the order now is.
    assert payment.status == PaymentStatus.PARTIALLY_REFUNDED
