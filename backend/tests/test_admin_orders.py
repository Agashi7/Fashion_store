"""Admin order queue + manual status update — Master Plan WP08-T40/T41."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.audit.models import AuditLog
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.payments.models import Payment, PaymentStatus
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.STAFF, phone="+919222200099") -> str:
    staff = Staff(name="Packer", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _make_customer(db_session, phone="+919222200001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _place_cod_order(db_session, customer, pincode="628501", price=500) -> Order:
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{pincode}", slug=f"cat-{pincode}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=f"item-{pincode}-{customer.phone[-4:]}", category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{pincode}-{customer.phone[-4:]}", price=price, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def test_T40_admin_queue_filters_by_status(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session)
    order = _place_cod_order(db_session, customer)  # CONFIRMED

    resp = client.get("/api/v1/orders/admin", params={"status": "confirmed"}, headers=headers)
    assert resp.status_code == 200, resp.text
    ids = {o["id"] for o in resp.json()}
    assert order.id in ids

    resp = client.get("/api/v1/orders/admin", params={"status": "delivered"}, headers=headers)
    assert order.id not in {o["id"] for o in resp.json()}


def test_T40_cod_by_route_query_returns_right_set(client, db_session):
    """'A COD-by-route query returns the right set' — filter by payment
    type + pincode together."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    customer_a = _make_customer(db_session, phone="+919222200002")
    customer_b = _make_customer(db_session, phone="+919222200003")
    order_route_1 = _place_cod_order(db_session, customer_a, pincode="628501")
    order_route_2 = _place_cod_order(db_session, customer_b, pincode="628502")

    resp = client.get(
        "/api/v1/orders/admin", params={"payment_type": "cod", "pincode": "628501"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    ids = {o["id"] for o in resp.json()}
    assert order_route_1.id in ids
    assert order_route_2.id not in ids


def test_admin_queue_requires_staff_auth(client, db_session):
    resp = client.get("/api/v1/orders/admin")
    assert resp.status_code == 401


def test_T41_manual_status_update_sets_staff_attribution(client, db_session):
    token = _staff_token(db_session, phone="+919222200004")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200005")
    order = _place_cod_order(db_session, customer)  # CONFIRMED

    resp = client.patch(
        f"/api/v1/orders/admin/{order.id}/status", json={"status": "packed"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "packed"

    db_session.refresh(order)
    packed_logs = [log for log in order.status_logs if log.status == OrderStatus.PACKED]
    assert len(packed_logs) == 1
    assert packed_logs[0].changed_by_staff_id is not None

    # ORD-4 is also an audit_log row for the mutation (RBAC-3 pattern).
    audit_rows = db_session.query(AuditLog).filter_by(entity_type="order", entity_id=order.id).all()
    assert len(audit_rows) == 1


def test_T41_illegal_transition_via_admin_returns_409(client, db_session):
    token = _staff_token(db_session, phone="+919222200006")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200007")
    order = _place_cod_order(db_session, customer)  # CONFIRMED

    resp = client.patch(
        f"/api/v1/orders/admin/{order.id}/status", json={"status": "delivered"}, headers=headers
    )
    assert resp.status_code == 409


def test_shipped_status_update_queues_notification(client, db_session, fake_whatsapp):
    token = _staff_token(db_session, phone="+919222200008")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200009")
    order = _place_cod_order(db_session, customer)
    fake_whatsapp.sent.clear()

    client.patch(f"/api/v1/orders/admin/{order.id}/status", json={"status": "packed"}, headers=headers)
    assert fake_whatsapp.sent == []  # no template for PACKED

    resp = client.patch(f"/api/v1/orders/admin/{order.id}/status", json={"status": "shipped"}, headers=headers)
    assert resp.status_code == 200
    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "order_shipped"


def test_admin_queue_exposes_customer_and_shipping_address(db_session, client):
    """F6 (admin fulfillment UI) needs to know who an order is for and
    where it ships — OrderOut previously carried neither, even though
    orders/documents.py's PDFs render exactly this via the same
    get_customer_display_name/get_display_address service helpers."""
    token = _staff_token(db_session, phone="+919222200010")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200011")
    order = _place_cod_order(db_session, customer, pincode="628502")

    resp = client.get("/api/v1/orders/admin", headers=headers)
    assert resp.status_code == 200, resp.text
    row = next(o for o in resp.json() if o["id"] == order.id)

    assert row["customer_phone"] == customer.phone
    assert row["customer_name"]  # falls back to "Customer" when unnamed, but is never blank
    assert row["shipping_address"]["city"] == "Kovilpatti"
    assert row["shipping_address"]["pincode"] == "628502"


def test_admin_queue_exposes_real_payment_status(client, db_session):
    """F23 (admin Orders redesign) needs the actual Payment row's status
    (pending/authorized/paid/...), not just payment_type — a COD order is
    genuinely unpaid until reconciled, which payment_type alone can't say."""
    token = _staff_token(db_session, phone="+919222200012")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200013")
    order = _place_cod_order(db_session, customer, pincode="628503")

    payment = db_session.query(Payment).filter(Payment.order_id == order.id).one()
    assert payment.status == PaymentStatus.PENDING  # real: COD starts unpaid

    resp = client.get("/api/v1/orders/admin", headers=headers)
    row = next(o for o in resp.json() if o["id"] == order.id)
    assert row["payment_status"] == "pending"

    payment.status = PaymentStatus.PAID
    db_session.commit()

    resp = client.get("/api/v1/orders/admin", headers=headers)
    row = next(o for o in resp.json() if o["id"] == order.id)
    assert row["payment_status"] == "paid"


def test_admin_queue_exposes_real_product_image_on_line_items(client, db_session):
    """F23 (admin Orders redesign) needs a real per-line-item product
    thumbnail — same primary-image pick already used on PLP/PDP/cart,
    not a fabricated placeholder."""
    token = _staff_token(db_session, phone="+919222200014")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200015")

    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628504"))
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat-img", slug="cat-img"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Imaged Item", slug="imaged-item", category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Red", sku="SKU-IMG", price=500, stock_qty=5)],
        ),
    )
    product_service.add_image(db_session, product.id, url="https://example.com/imaged-item.jpg", is_primary=True)

    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(delivery_method="cod", address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628504")),
    )

    resp = client.get("/api/v1/orders/admin", headers=headers)
    row = next(o for o in resp.json() if o["id"] == order.id)
    assert row["items"][0]["product_image_url"] == "https://example.com/imaged-item.jpg"


def test_order_item_image_is_none_when_product_has_no_image(client, db_session):
    token = _staff_token(db_session, phone="+919222200016")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919222200017")
    order = _place_cod_order(db_session, customer, pincode="628505")

    resp = client.get("/api/v1/orders/admin", headers=headers)
    row = next(o for o in resp.json() if o["id"] == order.id)
    assert row["items"][0]["product_image_url"] is None
