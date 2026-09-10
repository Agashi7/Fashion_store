"""CRM — Master Plan WP14: customer list + lifetime value (Module 11.1),
manual order creation (Module 11.2).
"""
import pytest
from fastapi import HTTPException

from app.core.security import hash_password
from app.modules.cart import service as cart_service
from app.modules.customers import service as customer_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderSource, OrderStatus
from app.modules.orders.schemas import ManualOrderCreateIn, ManualOrderItemIn, PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _make_customer(db_session, phone="+919111100001", name=None) -> Customer:
    customer = Customer(phone=phone, name=name, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _make_staff_id(db_session, phone="+919111199001") -> str:
    staff = Staff(name="Clerk", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff.id


def _seed_variant(db_session, price=1000, stock=10, slug="crm"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )
    return product.variants[0]


def _place_cod_order(db_session, customer, variant, pincode="630001", qty=1):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def test_list_customers_admin_returns_order_count_and_lifetime_value(db_session):
    customer = _make_customer(db_session, phone="+919111100002", name="Meena")
    variant = _seed_variant(db_session, price=500, slug="crm1")
    order = _place_cod_order(db_session, customer, variant, pincode="630002")

    rows, total = customer_service.list_customers_admin(db_session, search=None, limit=25, offset=0)
    row = next(r for r in rows if r["customer"].id == customer.id)
    assert row["order_count"] == 1
    assert row["lifetime_value"] == float(order.total)
    assert total >= 1


def test_search_filters_by_name_phone_or_email(db_session):
    _make_customer(db_session, phone="+919111100003", name="Kannan Textiles")
    _make_customer(db_session, phone="+919111100004", name="Someone Else")

    rows, total = customer_service.list_customers_admin(db_session, search="Kannan", limit=25, offset=0)
    assert total == 1
    assert rows[0]["customer"].name == "Kannan Textiles"

    rows, total = customer_service.list_customers_admin(db_session, search="9111100004", limit=25, offset=0)
    assert total == 1
    assert rows[0]["customer"].phone == "+919111100004"


def test_lifetime_value_excludes_cancelled_orders(db_session):
    customer = _make_customer(db_session, phone="+919111100005")
    variant = _seed_variant(db_session, price=800, slug="crm2")
    order = _place_cod_order(db_session, customer, variant, pincode="630003")
    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED)
    db_session.commit()

    rows, _ = customer_service.list_customers_admin(db_session, search=None, limit=25, offset=0)
    row = next(r for r in rows if r["customer"].id == customer.id)
    assert row["order_count"] == 1  # still counted as an order that existed
    assert row["lifetime_value"] == 0  # but contributes nothing to lifetime value


def test_get_customer_admin_detail_includes_order_history(db_session):
    customer = _make_customer(db_session, phone="+919111100006")
    variant = _seed_variant(db_session, price=300, slug="crm3")
    order = _place_cod_order(db_session, customer, variant, pincode="630004")

    detail = customer_service.get_customer_admin_detail(db_session, customer.id)
    assert detail["order_count"] == 1
    assert detail["lifetime_value"] == float(order.total)
    assert detail["orders"][0].id == order.id


def test_get_customer_admin_detail_missing_customer_404s(db_session):
    with pytest.raises(HTTPException) as exc_info:
        customer_service.get_customer_admin_detail(db_session, "does-not-exist")
    assert exc_info.value.status_code == 404


def test_create_manual_order_new_customer_cod_confirms_immediately(db_session):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="630005"))
    variant = _seed_variant(db_session, price=1000, stock=5, slug="crm4")
    staff_id = _make_staff_id(db_session, phone="+919111199001")

    payload = ManualOrderCreateIn(
        customer_phone="+919111100007",
        customer_name="Phone Customer",
        address=dict(line1="Shop Rd", city="Kovilpatti", state="Tamil Nadu", pincode="630005"),
        delivery_method="cod",
        items=[ManualOrderItemIn(variant_id=variant.id, quantity=2)],
    )
    order, stock_before = order_service.create_manual_order(db_session, staff_id=staff_id, payload=payload)
    db_session.commit()
    order_service.finalize_manual_order(db_session, order, stock_before)

    assert order.status == OrderStatus.CONFIRMED
    assert order.source == OrderSource.STAFF_MANUAL
    assert order.created_by_staff_id == staff_id
    assert float(order.subtotal) == 2000
    assert float(order.total) > 2000  # tax added

    customer = db_session.query(Customer).filter_by(phone="+919111100007").one()
    assert customer.name == "Phone Customer"

    variant_row = db_session.get(type(variant), variant.id)
    assert variant_row.stock_qty == 3  # 5 - 2


def test_create_manual_order_reuses_existing_customer_by_phone(db_session):
    existing = _make_customer(db_session, phone="+919111100008", name="Existing Name")
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="630006"))
    variant = _seed_variant(db_session, price=400, slug="crm5")
    staff_id = _make_staff_id(db_session, phone="+919111199002")

    payload = ManualOrderCreateIn(
        customer_phone="+919111100008", customer_name="Should Not Overwrite",
        address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="630006"),
        delivery_method="cod", items=[ManualOrderItemIn(variant_id=variant.id, quantity=1)],
    )
    order, _ = order_service.create_manual_order(db_session, staff_id=staff_id, payload=payload)
    db_session.commit()

    assert order.customer_id == existing.id
    db_session.refresh(existing)
    assert existing.name == "Existing Name"  # never overwritten


def test_manual_order_respects_cod_eligibility(db_session):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="630007", cod_enabled=False))
    variant = _seed_variant(db_session, price=400, slug="crm6")
    staff_id = _make_staff_id(db_session, phone="+919111199003")

    payload = ManualOrderCreateIn(
        customer_phone="+919111100009",
        address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="630007"),
        delivery_method="cod", items=[ManualOrderItemIn(variant_id=variant.id, quantity=1)],
    )
    with pytest.raises(HTTPException) as exc_info:
        order_service.create_manual_order(db_session, staff_id=staff_id, payload=payload)
    assert exc_info.value.status_code == 400


def test_manual_order_insufficient_stock_raises_400(db_session):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="630008"))
    variant = _seed_variant(db_session, price=400, stock=1, slug="crm7")
    staff_id = _make_staff_id(db_session, phone="+919111199004")

    payload = ManualOrderCreateIn(
        customer_phone="+919111100010",
        address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="630008"),
        delivery_method="cod", items=[ManualOrderItemIn(variant_id=variant.id, quantity=5)],
    )
    with pytest.raises(HTTPException) as exc_info:
        order_service.create_manual_order(db_session, staff_id=staff_id, payload=payload)
    assert exc_info.value.status_code == 400
