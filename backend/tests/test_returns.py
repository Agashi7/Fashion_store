"""Returns — Master Plan WP12: REV-1 (return window), REV-2 (no duplicate
active request), REV-3 (refund routing).
"""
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


def _place_order(db_session, customer, *, delivery_method, pincode, variants_qty: list[tuple], price=1000):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    for variant, qty in variants_qty:
        cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method=delivery_method,
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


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
    """REV-1."""
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(return_window_days=0))
    customer = _make_customer(db_session, phone="+919777700003")
    variant = _seed_variant(db_session, slug="rtn3")
    order = _place_order(db_session, customer, delivery_method="cod", pincode="629003", variants_qty=[(variant, 1)])
    order = _advance_to_delivered(db_session, order)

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

    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(customer)

    assert updated.status == ReturnStatus.REFUNDED
    assert updated.refund_type == RefundType.STORE_CREDIT
    assert float(refund_amount) == 1000
    assert float(customer.wallet_balance) == balance_before + 1000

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
    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=fake_gateway, staff_id=staff_id
    )
    db_session.commit()
    db_session.refresh(payment)

    assert updated.status == ReturnStatus.REFUNDED
    assert updated.refund_type == RefundType.GATEWAY_REFUND
    assert float(refund_amount) == float(order.items[0].price_at_purchase) * order.items[0].quantity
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
    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )

    assert float(refund_amount) == 1600.0  # 2000 list - 400 coupon, never the full 2000
    assert float(refund_amount) < float(order.total)  # cannot even claim GST was double-counted — still under total paid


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
    _, refund_a = returns_service.resolve_return(
        db_session, ret_a.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    assert float(refund_a) == 1350.0  # 1500 - 150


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
    _, refund_other = returns_service.resolve_return(
        db_session, ret_other.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    assert float(refund_other) == 1000.0  # full price — this line never had a discount
