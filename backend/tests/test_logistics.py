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


def _advance_to_out_for_delivery(db_session, order) -> Order:
    """COD collection can only be recorded once the courier has actually
    reached the customer — see logistics/service.py's own
    `_COLLECTABLE_STATUSES` comment."""
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    return order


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
    _advance_to_out_for_delivery(db_session, order)
    expected = float(logistics_service.expected_collection_amount(db_session, order))

    out = logistics_service.mark_collected(
        db_session, order.id, collected_amount=expected, courier_partner="Delhivery"
    )
    assert out["status"] == CODRemittanceStatus.COLLECTED
    assert out["courier_partner"] == "Delhivery"

    out = logistics_service.record_remittance(db_session, order.id, remitted_amount=expected)
    assert out["status"] == CODRemittanceStatus.REMITTED
    assert out["remitted_amount"] == expected


def test_remit_amount_mismatch_flags_discrepancy(db_session):
    """COD-5."""
    customer = _make_customer(db_session, phone="+919444400004")
    order = _place_cod_order(db_session, customer, pincode="628604", slug="logi4")
    _advance_to_out_for_delivery(db_session, order)
    expected = float(logistics_service.expected_collection_amount(db_session, order))

    logistics_service.mark_collected(db_session, order.id, collected_amount=expected, courier_partner="Delhivery")
    out = logistics_service.record_remittance(db_session, order.id, remitted_amount=expected - 50)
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
    _advance_to_out_for_delivery(db_session, order_a)
    customer_b = _make_customer(db_session, phone="+919444400010")
    order_b = _place_cod_order(db_session, customer_b, pincode="628610", slug="logi9b")

    expected_a = float(logistics_service.expected_collection_amount(db_session, order_a))
    logistics_service.mark_collected(db_session, order_a.id, collected_amount=expected_a, courier_partner="Delhivery")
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


# --- HIGH (pentest follow-up): a short-paid remittance can't be --------
# --- laundered into a clean REMITTED by re-collecting -------------------


def test_cannot_re_mark_collected_after_a_discrepancy_was_flagged(db_session):
    """A pentest pass found mark_collected ran regardless of the
    remittance's current status: re-running it after a DISCREPANCY had
    already been recorded let staff quietly overwrite the collected
    amount and, from there, re-remit a "matching" figure — a short
    payment already flagged as a discrepancy could be laundered into a
    clean REMITTED with nothing left showing the original gap."""
    customer = _make_customer(db_session, phone="+919444400012")
    order = _place_cod_order(db_session, customer, pincode="628612", slug="logi11")
    _advance_to_out_for_delivery(db_session, order)
    expected = float(logistics_service.expected_collection_amount(db_session, order))

    # Under-collect — immediately flags DISCREPANCY (the N2 fix below).
    out = logistics_service.mark_collected(db_session, order.id, collected_amount=1, courier_partner="Delhivery")
    assert out["status"] == CODRemittanceStatus.DISCREPANCY

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.mark_collected(
            db_session, order.id, collected_amount=expected, courier_partner="Delhivery"
        )
    assert exc_info.value.status_code == 400


def test_cannot_re_mark_collected_after_already_remitted(db_session):
    customer = _make_customer(db_session, phone="+919444400013")
    order = _place_cod_order(db_session, customer, pincode="628613", slug="logi12")
    _advance_to_out_for_delivery(db_session, order)
    expected = float(logistics_service.expected_collection_amount(db_session, order))

    logistics_service.mark_collected(db_session, order.id, collected_amount=expected, courier_partner="Delhivery")
    logistics_service.record_remittance(db_session, order.id, remitted_amount=expected)

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.mark_collected(
            db_session, order.id, collected_amount=expected, courier_partner="Delhivery"
        )
    assert exc_info.value.status_code == 400


# --- HIGH (pentest follow-up): the collected amount is never compared --
# --- against what the order actually owes --------------------------------


def test_under_collecting_flags_a_discrepancy_immediately(db_session):
    """A pentest pass found a ₹1 collection on a real order was recorded
    as a clean COLLECTED, identical in every way to a correct one —
    nothing anywhere compared it against what the order actually owes
    until (and unless) a remittance was later recorded against it."""
    customer = _make_customer(db_session, phone="+919444400014")
    order = _place_cod_order(db_session, customer, pincode="628614", slug="logi13", price=5000)
    _advance_to_out_for_delivery(db_session, order)

    out = logistics_service.mark_collected(db_session, order.id, collected_amount=1, courier_partner="Delhivery")
    assert out["status"] == CODRemittanceStatus.DISCREPANCY
    assert out["collected_amount"] == 1


# --- MEDIUM (pentest follow-up): cash can't be "collected" before -------
# --- the order has actually shipped to the customer ----------------------


@pytest.mark.parametrize(
    "n,blocked_status", enumerate([OrderStatus.CONFIRMED, OrderStatus.PACKED, OrderStatus.SHIPPED])
)
def test_cannot_mark_collected_before_out_for_delivery(db_session, n, blocked_status):
    customer = _make_customer(db_session, phone=f"+9194444002{n}0")
    order = _place_cod_order(db_session, customer, pincode=f"62862{n}", slug=f"logi14-{n}")
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY):
        if order.status == blocked_status:
            break
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.mark_collected(db_session, order.id, collected_amount=100, courier_partner="X")
    assert exc_info.value.status_code == 400


# --- MEDIUM (pentest follow-up): cancelling an order voids its still- ---
# --- pending remittance instead of leaving it stranded --------------------


def test_cancelling_an_order_voids_its_pending_remittance(db_session):
    customer = _make_customer(db_session, phone="+919444400015")
    order = _place_cod_order(db_session, customer, pincode="628616", slug="logi15")

    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED)
    db_session.commit()

    remittance = db_session.query(CODRemittance).filter_by(order_id=order.id).one()
    assert remittance.status == CODRemittanceStatus.VOIDED


# --- MEDIUM (pentest follow-up): a discrepancy can't be silently --------
# --- overwritten by recording a second remittance ------------------------


def test_cannot_record_a_second_remittance_after_a_discrepancy(db_session):
    """A pentest pass found this also accepted a remittance already
    sitting at DISCREPANCY, silently overwriting the original figures —
    a courier paying in two installments (₹3,000 then ₹2,000) had the
    second entry replace, not add to, the first, with nothing left
    showing it ever came in two parts."""
    customer = _make_customer(db_session, phone="+919444400016")
    order = _place_cod_order(db_session, customer, pincode="628617", slug="logi16")
    _advance_to_out_for_delivery(db_session, order)
    expected = float(logistics_service.expected_collection_amount(db_session, order))

    logistics_service.mark_collected(db_session, order.id, collected_amount=expected, courier_partner="Delhivery")
    logistics_service.record_remittance(db_session, order.id, remitted_amount=expected - 100)

    with pytest.raises(HTTPException) as exc_info:
        logistics_service.record_remittance(db_session, order.id, remitted_amount=100)
    assert exc_info.value.status_code == 400


# --- MEDIUM (pentest follow-up): manual token-advance orders must be ----
# --- capped at the order total, same as the online checkout flow ---------


def test_manual_order_token_advance_capped_at_order_total(db_session):
    """A pentest pass found create_manual_order used the raw advance
    setting unclamped — a ₹30 manual order against a ₹50 advance setting
    created a Payment for more than the order actually owed, which
    payments/service.py::create_payment_order then permanently refused
    to quote (it never lets a gateway payment exceed the payable total),
    leaving the order stuck with no way to actually pay the advance."""
    from app.modules.orders.models import OrderSource
    from app.modules.orders.schemas import ManualOrderCreateIn, ManualOrderItemIn
    from app.modules.staff.models import Staff, StaffRole
    from app.core.security import hash_password

    settings_service.update_settings(
        db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=True, cod_token_advance_amount=50)
    )
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628618"))
    product = _seed_product(db_session, price=30, slug="logi17")
    staff = Staff(name="Clerk", phone="+919444400017", password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)

    payload = ManualOrderCreateIn(
        customer_phone="+919444400018", customer_name="Manual Buyer",
        address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628618"),
        delivery_method="cod", items=[ManualOrderItemIn(variant_id=product.variants[0].id, quantity=1)],
    )
    order, _ = order_service.create_manual_order(db_session, staff_id=staff.id, payload=payload)
    db_session.commit()

    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert float(payment.amount) <= float(order.total)


# --- LOW (pentest follow-up): overly long text / unbounded amounts must -
# --- be rejected cleanly, not crash the database -------------------------


def test_mark_collected_rejects_an_overly_long_courier_partner():
    from pydantic import ValidationError

    from app.modules.logistics.schemas import MarkCollectedIn

    with pytest.raises(ValidationError):
        MarkCollectedIn(collected_amount=100, courier_partner="X" * 101)


def test_courier_assign_rejects_overly_long_fields():
    from pydantic import ValidationError

    from app.modules.orders.schemas import CourierAssignIn

    with pytest.raises(ValidationError):
        CourierAssignIn(courier_partner="X" * 101, tracking_number=None, awb_number=None)
    with pytest.raises(ValidationError):
        CourierAssignIn(courier_partner="Delhivery", tracking_number="T" * 101, awb_number=None)
    with pytest.raises(ValidationError):
        CourierAssignIn(courier_partner="Delhivery", tracking_number=None, awb_number="A" * 101)


def test_courier_assign_rejects_whitespace_only_courier_partner():
    from pydantic import ValidationError

    from app.modules.orders.schemas import CourierAssignIn

    with pytest.raises(ValidationError):
        CourierAssignIn(courier_partner="   ", tracking_number=None, awb_number=None)


def test_mark_collected_rejects_an_amount_above_the_db_column_limit():
    from pydantic import ValidationError

    from app.modules.logistics.schemas import MarkCollectedIn

    with pytest.raises(ValidationError):
        MarkCollectedIn(collected_amount=100_000_000, courier_partner=None)


def test_sub_paisa_rounding_does_not_falsely_flag_a_discrepancy(db_session):
    """A pentest pass found collected/remitted amounts compared as raw,
    unrounded floats — 100.004 collected vs. 100.001 remitted both store
    as ₹100.00 (the column is Numeric(10, 2)) but compared as different
    numbers, flagging a false DISCREPANCY for two amounts that are
    actually identical once saved."""
    customer = _make_customer(db_session, phone="+919444400019")
    order = _place_cod_order(db_session, customer, pincode="628619", slug="logi18")
    _advance_to_out_for_delivery(db_session, order)
    expected = float(logistics_service.expected_collection_amount(db_session, order))

    logistics_service.mark_collected(
        db_session, order.id, collected_amount=expected + 0.004, courier_partner="Delhivery"
    )
    out = logistics_service.record_remittance(db_session, order.id, remitted_amount=expected + 0.001)
    assert out["status"] == CODRemittanceStatus.REMITTED


# --- MEDIUM (pentest follow-up): courier assignment must not be allowed -
# --- on a cancelled order --------------------------------------------------


def test_cannot_assign_courier_to_a_cancelled_order(db_session):
    customer = _make_customer(db_session, phone="+919444400020")
    order = _place_cod_order(db_session, customer, pincode="628620", slug="logi19")
    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        order_service.assign_courier(
            db_session, order, courier_partner="Delhivery", tracking_number=None, awb_number=None
        )
    assert exc_info.value.status_code == 400


# --- INFO (pentest follow-up): list_remittances is paginated ------------


def test_list_remittances_respects_limit_and_offset(db_session):
    customer = _make_customer(db_session, phone="+919444400021")
    orders = [
        _place_cod_order(db_session, customer, pincode=f"6286{i}9", slug=f"logi20-{i}") for i in range(3)
    ]

    page1 = logistics_service.list_remittances(db_session, limit=2, offset=0)
    page2 = logistics_service.list_remittances(db_session, limit=2, offset=2)
    assert len(page1) == 2
    ids_seen = {r["order_id"] for r in page1} | {r["order_id"] for r in page2}
    assert {o.id for o in orders}.issubset(ids_seen)
