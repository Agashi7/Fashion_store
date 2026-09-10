"""HTTP-level smoke test for WP12's return request + admin queue/resolution
endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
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


def _staff_token(db_session, phone="+919888800001") -> str:
    staff = Staff(name="Returns Clerk", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def _customer_with_token(db_session, phone="+919888800002"):
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def _place_delivered_cod_order(db_session, customer, pincode="629101") -> Order:
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{pincode}", slug=f"cat-{pincode}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=f"item-{pincode}", category_id=category.id, base_price=600,
            variants=[VariantIn(size="M", color="Green", sku=f"SKU-{pincode}", price=600, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    return order


def test_request_return_via_http_and_admin_reject_flow(client, db_session):
    customer, token = _customer_with_token(db_session)
    order = _place_delivered_cod_order(db_session, customer)
    order_item_id = order.items[0].id

    resp = client.post(
        f"/api/v1/orders/{order.id}/return",
        data={"order_item_id": order_item_id, "reason": "size_fit"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    return_id = resp.json()["id"]
    assert resp.json()["status"] == "requested"
    assert resp.json()["photo_url"] is None

    resp = client.get("/api/v1/returns", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    assert return_id in {r["id"] for r in resp.json()}

    staff_token = _staff_token(db_session)
    staff_headers = {"Authorization": f"Bearer {staff_token}"}

    resp = client.get("/api/v1/returns/admin", params={"status": "requested"}, headers=staff_headers)
    assert resp.status_code == 200, resp.text
    assert return_id in {r["id"] for r in resp.json()}

    resp = client.patch(
        f"/api/v1/returns/admin/{return_id}/resolve",
        json={"approve": False, "note": "Item shows normal wear, not a defect"},
        headers=staff_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "rejected"


def test_request_return_requires_customer_auth(client, db_session):
    resp = client.post("/api/v1/orders/some-order-id/return", data={"order_item_id": "x", "reason": "other"})
    assert resp.status_code == 401


def test_returns_admin_endpoints_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/returns/admin")
    assert resp.status_code == 401


def test_admin_approve_prepaid_return_via_http_triggers_refund(client, db_session, fake_gateway):
    customer, token = _customer_with_token(db_session, phone="+919888800003")
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="629102"))
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat-629102", slug="cat-629102"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug="item-629102", category_id=category.id, base_price=700,
            variants=[VariantIn(size="M", color="Blue", sku="SKU-629102", price=700, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="prepaid",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="629102"),
        ),
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_http_test"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)

    resp = client.post(
        f"/api/v1/orders/{order.id}/return",
        data={"order_item_id": order.items[0].id, "reason": "damaged"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    return_id = resp.json()["id"]

    staff_token = _staff_token(db_session, phone="+919888800004")
    resp = client.patch(
        f"/api/v1/returns/admin/{return_id}/resolve",
        json={"approve": True},
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "refunded"
    assert resp.json()["refund_type"] == "gateway_refund"
    assert len(fake_gateway.refunds) == 1
