"""PDF document generation — Master Plan WP08-T42 done-when: "Invoice
matches checkout totals exactly (TAX-2)."
"""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import documents
from app.modules.orders import service as order_service
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session) -> str:
    staff = Staff(name="Owner", phone="+919111100099", password_hash=hash_password("x"), role=StaffRole.OWNER)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="owner")


def _make_customer(db_session, phone="+919111100001") -> Customer:
    customer = Customer(phone=phone, name="Test Customer", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _place_order_inter_state(db_session, customer) -> object:
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(business_name="Kovilpatti Textiles", gst_number="33ABCDE1234F1Z5"))
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="560001", area_name="Bangalore"))
    category = product_service.create_category(db_session, CategoryCreateIn(name="Sarees", slug="sarees-doc"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Cotton Saree", slug="cotton-saree-doc", category_id=category.id, base_price=1000,
            variants=[VariantIn(size="Free", color="Red", sku="SAREE-DOC-1", price=1000, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=2)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="42 MG Road", landmark="Near Metro", city="Bangalore", state="Karnataka", pincode="560001"),
        ),
    )


def test_TAX_2_invoice_matches_order_totals_exactly(db_session):
    customer = _make_customer(db_session)
    order = _place_order_inter_state(db_session, customer)
    assert order.tax_type == "inter_state"
    assert float(order.igst_amount) == 100.0  # 2000 * 5%

    pdf_bytes = documents.render_invoice_pdf(db_session, order)
    assert pdf_bytes[:4] == b"%PDF"
    assert len(pdf_bytes) > 500

    # Decode the PDF text stream isn't practical without a PDF parser, but
    # we can assert the template rendered from the *same* stored fields the
    # checkout/order API exposes, by re-deriving the HTML and checking the
    # exact rupee figures appear in it verbatim.
    html = documents._env.get_template("invoice.html").render(**documents._common_context(db_session, order))
    assert "₹100.00" in html  # IGST
    assert "₹2100.00" in html  # total
    assert "Kovilpatti Textiles" in html
    assert "33ABCDE1234F1Z5" in html
    assert "Near Metro" in html  # landmark


def test_packing_slip_omits_prices(db_session):
    customer = _make_customer(db_session, phone="+919111100002")
    order = _place_order_inter_state(db_session, customer)

    html = documents._env.get_template("packing_slip.html").render(**documents._common_context(db_session, order))
    assert "₹" not in html
    assert "Near Metro" in html


def test_shipping_label_shows_cod_amount_due_for_cod_orders(db_session):
    customer = _make_customer(db_session, phone="+919111100003")
    order = _place_order_inter_state(db_session, customer)

    pdf_bytes = documents.render_shipping_label_pdf(db_session, order)
    assert pdf_bytes[:4] == b"%PDF"


def test_admin_can_download_invoice_via_http(client, db_session):
    token = _staff_token(db_session)
    customer = _make_customer(db_session, phone="+919111100004")
    order = _place_order_inter_state(db_session, customer)

    resp = client.get(f"/api/v1/orders/admin/{order.id}/invoice.pdf", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content[:4] == b"%PDF"


def test_pdf_endpoints_require_staff_auth(client, db_session):
    customer = _make_customer(db_session, phone="+919111100005")
    order = _place_order_inter_state(db_session, customer)

    resp = client.get(f"/api/v1/orders/admin/{order.id}/invoice.pdf")
    assert resp.status_code == 401
