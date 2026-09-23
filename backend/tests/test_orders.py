"""Orders — Master Plan WP06-T30/T31/T35 done-when checks: IDM-1, COD-1,
COD-2, ORD-1, ORD-4.
"""
import pytest
from fastapi import HTTPException

from app.modules.cart import service as cart_service
from app.modules.coupons.models import Coupon, DiscountType
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.models import ProductVariant
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn


def _make_customer(db_session, phone="+919555500001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_product(db_session, price=1000, stock=5, slug="saree"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )


def _seed_pincode(db_session, pincode="628501", cod_enabled=True):
    settings_service.create_pincode(
        db_session, ServiceablePincodeIn(pincode=pincode, area_name="Kovilpatti", cod_enabled=cod_enabled)
    )


def _cart_with_item(db_session, customer, variant, qty=1):
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    return cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)


def _place(db_session, cart, customer, **overrides):
    payload = dict(
        delivery_method="cod",
        address=dict(line1="12 Main St", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
    )
    payload.update(overrides)
    return order_service.place_order(db_session, cart=cart, customer=customer, payload=PlaceOrderIn(**payload))


def test_IDM_1_stock_deducted_and_order_created_atomically(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=2)

    order = _place(db_session, cart, customer)

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 3  # 5 - 2
    assert order.status == OrderStatus.CONFIRMED  # plain COD confirms immediately
    assert len(order.items) == 1


def test_IDM_1_failed_coupon_redemption_rolls_back_stock_deduction(db_session):
    """If the coupon becomes invalid between cart-read and placement, the
    whole transaction rolls back — stock is NOT left decremented."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    # An already-expired coupon applied to the cart.
    from datetime import timedelta

    from app.core.time import utcnow

    coupon = Coupon(code="EXPIRED10", discount_type=DiscountType.PERCENT, value=10, expires_at=utcnow() - timedelta(days=1))
    db_session.add(coupon)
    cart.coupon_code = "EXPIRED10"
    db_session.commit()

    with pytest.raises(HTTPException):
        _place(db_session, cart, customer)

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5  # unchanged — the whole placement rolled back

    assert db_session.query(Order).count() == 0


def test_COD_1_order_value_cap_blocks_cod_and_guides_to_prepaid(db_session):
    _seed_pincode(db_session)
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_max_order_value=500))
    product = _seed_product(db_session, price=1000, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    with pytest.raises(HTTPException) as exc_info:
        _place(db_session, cart, customer)
    assert exc_info.value.status_code == 400
    assert "prepaid" in exc_info.value.detail.lower()


def test_COD_2_pincode_level_cod_disable_blocks_cod(db_session):
    _seed_pincode(db_session, pincode="628502", cod_enabled=False)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    with pytest.raises(HTTPException) as exc_info:
        _place(
            db_session, cart, customer,
            address=dict(line1="X", city="Y", state="Tamil Nadu", pincode="628502"),
        )
    assert exc_info.value.status_code == 400
    assert "prepaid" in exc_info.value.detail.lower()


def test_ORD_1_illegal_transition_returns_409(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)  # now CONFIRMED

    with pytest.raises(HTTPException) as exc_info:
        order_service.transition_order_status(db_session, order, OrderStatus.SHIPPED)  # skips PACKED
    assert exc_info.value.status_code == 409


def test_ORD_1_valid_transition_sequence_succeeds(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    order_service.transition_order_status(db_session, order, OrderStatus.SHIPPED)
    db_session.commit()
    assert order.status == OrderStatus.SHIPPED


def test_ORD_4_every_change_is_logged(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED, staff_id="staff-123")
    db_session.commit()

    statuses = [(log.status, log.changed_by_staff_id) for log in order.status_logs]
    assert (OrderStatus.PLACED, None) in statuses
    assert (OrderStatus.CONFIRMED, None) in statuses
    assert (OrderStatus.PACKED, "staff-123") in statuses


def test_self_service_cancel_allowed_before_cutoff(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)  # CONFIRMED, before default cutoff "packed"

    cancelled = order_service.self_service_cancel(db_session, order, customer_id=customer.id)
    assert cancelled.status == OrderStatus.CANCELLED


def test_self_service_cancel_blocked_after_cutoff(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)
    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        order_service.self_service_cancel(db_session, order, customer_id=customer.id)
    assert exc_info.value.status_code == 409


def test_self_service_cancel_restocks_inventory(db_session):
    """A pentest pass found cancelling an order never returned its stock —
    place+cancel cost a shopper nothing (COD, no payment captured) while
    permanently erasing real inventory. `transition_order_status` must
    now restock every line when an order moves to CANCELLED."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=2)
    order = _place(db_session, cart, customer)  # CONFIRMED, stock now 3

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 3

    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    db_session.refresh(variant)
    assert variant.stock_qty == 5  # fully restored


def test_repeated_place_and_cancel_never_loses_stock(db_session):
    """The exact exploit chain: place an order, cancel it, repeat. Stock
    must return to its starting point every time, not drain to zero."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    variant = product.variants[0]

    for _ in range(3):
        cart = _cart_with_item(db_session, customer, variant, qty=5)
        order = _place(db_session, cart, customer)
        db_session.refresh(variant)
        assert variant.stock_qty == 0

        order_service.self_service_cancel(db_session, order, customer_id=customer.id)
        db_session.refresh(variant)
        assert variant.stock_qty == 5


def test_admin_cancel_via_transition_order_status_restocks_too(db_session):
    """The same restock must happen regardless of which caller drives the
    transition — an admin status update, not just self-service cancel."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=3)
    order = _place(db_session, cart, customer)  # CONFIRMED, stock now 2

    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED, staff_id="staff-123")
    db_session.commit()

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5


def test_cart_cleared_after_cod_confirmation_but_not_before(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    _place(db_session, cart, customer)

    db_session.refresh(cart)
    assert cart.items == []


# --- W1 pentest fix: a withdrawn product must not be checkable out ---------


def test_place_order_rejects_a_withdrawn_product_already_in_cart(db_session):
    """A pentest pass found a cart line added before its product was
    withdrawn (Product.is_active False) could still be checked out — only
    `variant.is_active` was ever checked in `_deduct_stock_or_raise`."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5, slug="saree-withdrawn-order")
    customer = _make_customer(db_session, phone="+919555500099")
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    product.is_active = False
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        _place(db_session, cart, customer)
    assert exc_info.value.status_code == 400

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5  # untouched — the order never went through
