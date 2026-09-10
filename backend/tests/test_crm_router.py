"""HTTP-level smoke test for WP14's CRM endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, phone="+919111200001") -> str:
    staff = Staff(name="Clerk", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def _make_customer(db_session, phone="+919111200002", name="Test Customer") -> Customer:
    customer = Customer(phone=phone, name=name, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def test_admin_customer_list_and_detail_via_http(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    customer = _make_customer(db_session)

    resp = client.get("/api/v1/customers/admin", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(c["id"] == customer.id for c in body["items"])

    resp = client.get(f"/api/v1/customers/admin/{customer.id}", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == customer.id
    assert resp.json()["order_count"] == 0
    assert resp.json()["orders"] == []


def test_admin_customer_list_search(client, db_session):
    token = _staff_token(db_session, phone="+919111200003")
    headers = {"Authorization": f"Bearer {token}"}
    _make_customer(db_session, phone="+919111200004", name="Unique Search Name")

    resp = client.get("/api/v1/customers/admin", params={"search": "Unique Search Name"}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["total"] == 1


def test_customers_admin_requires_staff_auth(client, db_session):
    resp = client.get("/api/v1/customers/admin")
    assert resp.status_code == 401


def test_create_manual_order_via_http(client, db_session):
    token = _staff_token(db_session, phone="+919111200005")
    headers = {"Authorization": f"Bearer {token}"}
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="630101"))
    category = product_service.create_category(db_session, CategoryCreateIn(name="CRM Cat", slug="crm-cat-http"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Phone Order Item", slug="phone-order-item", category_id=category.id, base_price=650,
            variants=[VariantIn(size="M", color="Green", sku="SKU-CRM-HTTP", price=650, stock_qty=10)],
        ),
    )

    resp = client.post(
        "/api/v1/orders/admin/manual",
        json={
            "customer_phone": "+919111200006",
            "customer_name": "Walk-in Customer",
            "address": {"line1": "Main Rd", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "630101"},
            "delivery_method": "cod",
            "items": [{"variant_id": product.variants[0].id, "quantity": 1}],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "confirmed"
    assert len(body["items"]) == 1


def test_manual_order_requires_staff_auth(client, db_session):
    resp = client.post(
        "/api/v1/orders/admin/manual",
        json={
            "customer_phone": "+919111200007", "delivery_method": "cod",
            "address": {"line1": "X", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "630102"},
            "items": [{"variant_id": "does-not-exist", "quantity": 1}],
        },
    )
    assert resp.status_code == 401
