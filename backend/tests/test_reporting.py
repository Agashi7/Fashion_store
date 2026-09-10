"""Reporting — Master Plan WP09 done-when: "Owner sees the day at a
glance."
"""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.reporting import service as reporting_service
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.OWNER, phone="+919666600099") -> str:
    staff = Staff(name="Boss", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _make_customer(db_session, phone="+919666600001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_category_product(db_session, slug, price, stock=10, threshold=5):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name=f"Product {slug}", slug=slug, category_id=category.id, base_price=price,
            low_stock_threshold=threshold,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )
    return category, product


def _place_cod_order(db_session, customer, product, qty=1, pincode="628501"):
    if settings_service.check_serviceability(db_session, pincode).serviceable is False:
        settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def test_dashboard_counts_todays_confirmed_orders_and_revenue(db_session):
    customer = _make_customer(db_session)
    _, product = _seed_category_product(db_session, "dash1", price=500)
    order = _place_cod_order(db_session, customer, product)  # CONFIRMED immediately (plain COD)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.today_orders_count == 1
    assert summary.today_revenue == float(order.total)


def test_dashboard_excludes_cancelled_orders_from_revenue(db_session):
    customer = _make_customer(db_session, phone="+919666600002")
    _, product = _seed_category_product(db_session, "dash2", price=500)
    order = _place_cod_order(db_session, customer, product)
    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.today_orders_count == 0
    assert summary.today_revenue == 0.0


def test_dashboard_pending_to_pack_counts_confirmed_orders(db_session):
    customer = _make_customer(db_session, phone="+919666600003")
    _, product = _seed_category_product(db_session, "dash3", price=500)
    order = _place_cod_order(db_session, customer, product)
    assert order.status.value == "confirmed"

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.pending_to_pack_count == 1

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.pending_to_pack_count == 0


def test_dashboard_low_stock_alert(db_session):
    _seed_category_product(db_session, "lowstock", price=200, stock=3, threshold=5)
    _seed_category_product(db_session, "healthy", price=200, stock=50, threshold=5)

    summary = reporting_service.get_dashboard_summary(db_session)
    names = {v.product_name for v in summary.low_stock_variants}
    assert "Product lowstock" in names
    assert "Product healthy" not in names


def test_dashboard_top_selling_products_ranked_by_units(db_session):
    customer = _make_customer(db_session, phone="+919666600004")
    _, popular = _seed_category_product(db_session, "popular", price=100, stock=20)
    _, rare = _seed_category_product(db_session, "rare", price=100, stock=20)
    _place_cod_order(db_session, customer, popular, qty=5, pincode="628501")
    _place_cod_order(db_session, customer, rare, qty=1, pincode="628501")

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.top_selling_products[0].product_name == "Product popular"
    assert summary.top_selling_products[0].units_sold == 5


def test_sales_report_filters_by_category_and_product(db_session):
    customer = _make_customer(db_session, phone="+919666600005")
    cat_a, product_a = _seed_category_product(db_session, "reportA", price=300)
    cat_b, product_b = _seed_category_product(db_session, "reportB", price=400)
    _place_cod_order(db_session, customer, product_a, pincode="628501")
    _place_cod_order(db_session, customer, product_b, pincode="628501")

    report = reporting_service.get_sales_report(db_session, category_id=cat_a.id)
    assert len(report.rows) == 1
    assert report.rows[0].product_name == "Product reportA"

    report = reporting_service.get_sales_report(db_session, product_id=product_b.id)
    assert len(report.rows) == 1
    assert report.rows[0].product_name == "Product reportB"

    report_all = reporting_service.get_sales_report(db_session)
    assert len(report_all.rows) == 2
    assert report_all.total_revenue == 700.0


def test_sales_report_csv_export_contains_rows_and_total(db_session):
    customer = _make_customer(db_session, phone="+919666600006")
    _, product = _seed_category_product(db_session, "csvtest", price=150)
    _place_cod_order(db_session, customer, product, pincode="628501")

    report = reporting_service.get_sales_report(db_session)
    csv_text = reporting_service.render_sales_report_csv(report)
    assert "Product csvtest" in csv_text
    assert "TOTAL" in csv_text
    assert "150.00" in csv_text


def test_reporting_endpoints_require_owner_role(client, db_session):
    staff_token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666600007")
    resp = client.get("/api/v1/reporting/dashboard", headers={"Authorization": f"Bearer {staff_token}"})
    assert resp.status_code == 403

    resp = client.get("/api/v1/reporting/dashboard")
    assert resp.status_code == 401


def test_owner_can_access_dashboard_and_csv_via_http(client, db_session):
    owner_token = _staff_token(db_session)

    resp = client.get("/api/v1/reporting/dashboard", headers={"Authorization": f"Bearer {owner_token}"})
    assert resp.status_code == 200

    resp = client.get("/api/v1/reporting/sales/export.csv", headers={"Authorization": f"Bearer {owner_token}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
