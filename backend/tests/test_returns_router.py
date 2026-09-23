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


# --- RT3/RT4/RT5/RT7 pentest fixes ------------------------------------------

def test_second_item_of_a_partially_refunded_prepaid_order_can_still_be_gateway_refunded(
    client, db_session, fake_gateway
):
    """A pentest pass found the *first* return on a multi-item prepaid
    order refunded fine and flipped the payment to
    PARTIALLY_REFUNDED — but every return after that then hit
    `payment.status != PaymentStatus.PAID` and got rejected outright,
    pushing staff into store credit for money the shopper paid by
    card/UPI."""
    customer, token = _customer_with_token(db_session, phone="+919888800005")
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="629103"))
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat-629103", slug="cat-629103"))
    va = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item A", slug="item-629103a", category_id=category.id, base_price=1000,
            variants=[VariantIn(size="M", color="Red", sku="SKU-629103A", price=1000, stock_qty=5)],
        ),
    ).variants[0]
    vb = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item B", slug="item-629103b", category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Blue", sku="SKU-629103B", price=500, stock_qty=5)],
        ),
    ).variants[0]
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=va.id, quantity=1)
    cart_service.add_item(db_session, cart, variant_id=vb.id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="prepaid",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="629103"),
        ),
    )
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    payment.status = PaymentStatus.PAID
    payment.razorpay_payment_id = "pay_http_test_2"
    order_service.transition_order_status(db_session, order, OrderStatus.CONFIRMED)
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)

    staff_token = _staff_token(db_session, phone="+919888800006")
    staff_headers = {"Authorization": f"Bearer {staff_token}"}

    for item in order.items:
        resp = client.post(
            f"/api/v1/orders/{order.id}/return",
            data={"order_item_id": item.id, "reason": "damaged"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201, resp.text
        return_id = resp.json()["id"]
        resp = client.patch(
            f"/api/v1/returns/admin/{return_id}/resolve", json={"approve": True}, headers=staff_headers
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["refund_type"] == "gateway_refund"

    assert len(fake_gateway.refunds) == 2
    db_session.refresh(payment)
    assert payment.status == PaymentStatus.REFUNDED  # both items done


def test_return_photo_not_uploaded_when_request_is_ineligible(client, db_session, monkeypatch):
    """A pentest pass found a stranger's return request against someone
    else's order still uploaded the photo to Cloudinary before the
    ownership check ran — a wasted, orphaned file in the victim
    order's folder even though the request itself correctly 404s."""
    from app.modules.orders import router as orders_router

    uploads = []
    monkeypatch.setattr(orders_router, "upload_image", lambda contents, folder: uploads.append(folder) or "https://x/y.jpg")

    owner, _ = _customer_with_token(db_session, phone="+919888800007")
    order = _place_delivered_cod_order(db_session, owner, pincode="629104")
    _, attacker_token = _customer_with_token(db_session, phone="+919888800008")

    resp = client.post(
        f"/api/v1/orders/{order.id}/return",
        data={"order_item_id": order.items[0].id, "reason": "damaged"},
        files={"photo": ("a.jpg", b"fake image bytes", "image/jpeg")},
        headers={"Authorization": f"Bearer {attacker_token}"},
    )
    assert resp.status_code == 404, resp.text
    assert uploads == []  # nothing was ever uploaded


def test_return_photo_rejects_non_image_and_oversized_files(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919888800009")
    order = _place_delivered_cod_order(db_session, customer, pincode="629105")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        f"/api/v1/orders/{order.id}/return",
        data={"order_item_id": order.items[0].id, "reason": "damaged"},
        files={"photo": ("malware.exe", b"MZ" + b"\0" * 100, "application/octet-stream")},
        headers=headers,
    )
    assert resp.status_code == 400, resp.text

    oversized = b"\0" * (5 * 1024 * 1024 + 1)
    resp = client.post(
        f"/api/v1/orders/{order.id}/return",
        data={"order_item_id": order.items[0].id, "reason": "damaged"},
        files={"photo": ("big.jpg", oversized, "image/jpeg")},
        headers=headers,
    )
    assert resp.status_code == 413, resp.text


def test_resolution_note_over_max_length_rejected(client, db_session, fake_gateway):
    customer, token = _customer_with_token(db_session, phone="+919888800010")
    order = _place_delivered_cod_order(db_session, customer, pincode="629106")
    resp = client.post(
        f"/api/v1/orders/{order.id}/return",
        data={"order_item_id": order.items[0].id, "reason": "other"},
        headers={"Authorization": f"Bearer {token}"},
    )
    return_id = resp.json()["id"]

    staff_token = _staff_token(db_session, phone="+919888800011")
    resp = client.patch(
        f"/api/v1/returns/admin/{return_id}/resolve",
        json={"approve": False, "note": "x" * 2001},
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert resp.status_code == 422, resp.text


def test_return_window_days_rejects_out_of_range_values(client, db_session):
    from app.modules.staff.models import Staff, StaffRole

    owner = Staff(name="Owner", phone="+919888800012", password_hash=hash_password("x"), role=StaffRole.OWNER)
    db_session.add(owner)
    db_session.commit()
    db_session.refresh(owner)
    token = create_token(subject=owner.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="owner")

    for bad_value in (0, -5, 366, 1_000_000_000):
        resp = client.put(
            "/api/v1/settings", json={"return_window_days": bad_value},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 422, (bad_value, resp.text)
