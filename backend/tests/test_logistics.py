"""Logistics — Master Plan WP11: courier assignment (Module 10.4) and COD
reconciliation (Module 10.5, COD-4/COD-5).
"""
import pytest
from fastapi import HTTPException

from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.logistics import service as logistics_service
from app.modules.logistics.models import CODRemittance, CODRemittanceStatus
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.payments.models import Payment, PaymentStatus, PaymentType
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn


def _make_customer(db_session, phone="+919444400001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_product(db_session, price=1000, stock=5, slug="logi"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )


def _place_cod_order(db_session, customer, pincode="628601", slug="logi", price=1000) -> Order:
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    product = _seed_product(db_session, price=price, slug=slug)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def _place_prepaid_order(db_session, customer, pincode="628602", slug="logi-pp", price=1000) -> Order:
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    product = _seed_product(db_session, price=price, slug=slug)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="prepaid",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def test_placing_cod_order_creates_pending_remittance(db_session):
    customer = _make_customer(db_session)
    order = _place_cod_order(db_session, customer)

    remittance = db_session.query(CODRemittance).filter_by(order_id=order.id).one()
    assert remittance.status == CODRemittanceStatus.PENDING
    assert remittance.collected_amount is None


def test_placing_prepaid_order_creates_no_remittance(db_session):
    customer = _make_customer(db_session, phone="+919444400002")
    order = _place_prepaid_order(db_session, customer)

    assert db_session.query(CODRemittance).filter_by(order_id=order.id).one_or_none() is None


def test_mark_collected_then_remit_matching_amount_marks_remitted(db_session):
    customer = _make_customer(db_session, phone="+919444400003")
    order = _place_cod_order(db_session, customer, pincode="628603", slug="logi3")

    out = logistics_service.mark_collected(db_session, order.id, collected_amount=1000, courier_partner="Delhivery")
    assert out["status"] == CODRemittanceStatus.COLLECTED
    assert out["courier_partner"] == "Delhivery"

    out = logistics_service.record_remittance(db_session, order.id, remitted_amount=1000)
    assert out["status"] == CODRemittanceStatus.REMITTED
    assert out["remitted_amount"] == 1000


def test_remit_amount_mismatch_flags_discrepancy(db_session):
    """COD-5."""
    customer = _make_customer(db_session, phone="+919444400004")
    order = _place_cod_order(db_session, customer, pincode="628604", slug="logi4")

    logistics_service.mark_collected(db_session, order.id, collected_amount=1000, courier_partner="Delhivery")
    out = logistics_service.record_remittance(db_session, order.id, remitted_amount=950)
    assert out["status"] == CODRemittanceStatus.DISCREPANCY


def test_cannot_remit_before_collected(db_session):
    """COD-4."""
    customer = _make_customer(db_session, phone="+919444400005")
    order = _place_cod_order(db_session, customer, pincode="628605", slug="logi5")

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.record_remittance(db_session, order.id, remitted_amount=1000)
    assert exc_info.value.status_code == 400


def test_cannot_mark_collected_for_cancelled_order(db_session):
    customer = _make_customer(db_session, phone="+919444400006")
    order = _place_cod_order(db_session, customer, pincode="628606", slug="logi6")
    # Plain COD auto-confirms; cancel it from Confirmed.
    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.mark_collected(db_session, order.id, collected_amount=1000, courier_partner=None)
    assert exc_info.value.status_code == 400


def test_expected_amount_deducts_paid_token_advance(db_session):
    settings_service.update_settings(
        db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=True, cod_token_advance_amount=50)
    )
    customer = _make_customer(db_session, phone="+919444400007")
    order = _place_cod_order(db_session, customer, pincode="628607", slug="logi7", price=1000)

    # Token-advance COD orders stay PLACED until the advance payment webhook
    # confirms it — mark the advance payment PAID by hand to simulate that.
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert payment.payment_type == PaymentType.COD_TOKEN_ADVANCE
    payment.status = PaymentStatus.PAID
    db_session.commit()
    db_session.refresh(order)

    out = logistics_service.get_remittance_out(db_session, order.id)
    # order.total includes GST on top of the ₹1000 price — the expected
    # collection amount is the *order total* minus the ₹50 advance already
    # paid via the gateway, not the pre-tax price minus the advance.
    assert out["expected_amount"] == float(order.total) - 50


def test_courier_assignment_updates_order_fields(db_session):
    customer = _make_customer(db_session, phone="+919444400008")
    order = _place_cod_order(db_session, customer, pincode="628608", slug="logi8")

    order_service.assign_courier(
        db_session, order, courier_partner="ST Courier", tracking_number="TRK123", awb_number="AWB456"
    )
    db_session.commit()
    db_session.refresh(order)
    assert order.courier_partner == "ST Courier"
    assert order.tracking_number == "TRK123"
    assert order.awb_number == "AWB456"


def test_list_remittances_filters_by_status(db_session):
    customer = _make_customer(db_session, phone="+919444400009")
    order_a = _place_cod_order(db_session, customer, pincode="628609", slug="logi9a")
    customer_b = _make_customer(db_session, phone="+919444400010")
    order_b = _place_cod_order(db_session, customer_b, pincode="628610", slug="logi9b")

    logistics_service.mark_collected(db_session, order_a.id, collected_amount=1000, courier_partner="Delhivery")
    db_session.commit()

    pending = logistics_service.list_remittances(db_session, status_filter=CODRemittanceStatus.PENDING)
    collected = logistics_service.list_remittances(db_session, status_filter=CODRemittanceStatus.COLLECTED)

    assert order_b.id in {r["order_id"] for r in pending}
    assert order_a.id not in {r["order_id"] for r in pending}
    assert order_a.id in {r["order_id"] for r in collected}


def test_get_remittance_for_non_cod_order_404s(db_session):
    customer = _make_customer(db_session, phone="+919444400011")
    order = _place_prepaid_order(db_session, customer, pincode="628611", slug="logi10")

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.get_remittance_out(db_session, order.id)
    assert exc_info.value.status_code == 404
