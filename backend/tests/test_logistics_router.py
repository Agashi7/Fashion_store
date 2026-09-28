"""HTTP-level smoke test for WP11's courier assignment + COD reconciliation
endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, phone="+919555600001") -> str:
    staff = Staff(name="Logistics Clerk", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def _make_customer(db_session, phone="+919555600002") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _place_cod_order(db_session, customer, pincode="628701"):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{pincode}", slug=f"cat-{pincode}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=f"item-{pincode}", category_id=category.id, base_price=800,
            variants=[VariantIn(size="M", color="Blue", sku=f"SKU-{pincode}", price=800, stock_qty=5)],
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


def test_courier_assignment_and_cod_reconciliation_flow_via_http(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session)
    order = _place_cod_order(db_session, customer)

    resp = client.patch(
        f"/api/v1/orders/admin/{order.id}/courier",
        json={"courier_partner": "Delhivery", "tracking_number": "TRK-1", "awb_number": "AWB-1"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["courier_partner"] == "Delhivery"
    assert resp.json()["tracking_number"] == "TRK-1"

    resp = client.get(f"/api/v1/logistics/cod-remittances/{order.id}", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "pending"
    expected_amount = resp.json()["expected_amount"]  # order total (₹800 + GST), no advance to deduct

    # Cash can only be recorded as collected once the courier has
    # actually reached the customer (logistics/service.py's own
    # _COLLECTABLE_STATUSES comment).
    for target_status in ("packed", "shipped", "out_for_delivery"):
        resp = client.patch(
            f"/api/v1/orders/admin/{order.id}/status", json={"status": target_status}, headers=headers
        )
        assert resp.status_code == 200, resp.text

    resp = client.post(
        f"/api/v1/logistics/cod-remittances/{order.id}/collect",
        json={"collected_amount": expected_amount},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "collected"
    assert resp.json()["courier_partner"] == "Delhivery"  # fell back to the order's assigned courier

    resp = client.post(
        f"/api/v1/logistics/cod-remittances/{order.id}/remit",
        json={"remitted_amount": expected_amount},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "remitted"

    resp = client.get("/api/v1/logistics/cod-remittances", params={"status": "remitted"}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert order.id in {r["order_id"] for r in resp.json()}


def test_logistics_endpoints_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/logistics/cod-remittances")
    assert resp.status_code == 401


def test_remit_before_collect_returns_400_via_http(client, db_session):
    token = _staff_token(db_session, phone="+919555600003")
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session, phone="+919555600004")
    order = _place_cod_order(db_session, customer, pincode="628702")

    resp = client.post(
        f"/api/v1/logistics/cod-remittances/{order.id}/remit",
        json={"remitted_amount": 800},
        headers=headers,
    )
    assert resp.status_code == 400
