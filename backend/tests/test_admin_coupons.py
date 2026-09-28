"""Admin coupon list/create/analytics — F28 admin Coupons redesign +
F29's real-data KPI/chart backing. Prior coverage (test_coupons.py) is
all service-level CPN-1..4 discount-eligibility behavior; this file
exercises the `/coupons` router responses themselves.
"""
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


def _staff_token(db_session, role=StaffRole.STAFF, phone="+919222200098") -> str:
    staff = Staff(name="Marketer", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _place_order_with_coupon(db_session, *, coupon_code: str, phone="+919222200077", pincode="628511", price=1000):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)

    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{pincode}", slug=f"cat-{pincode}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=f"item-{pincode}", category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{pincode}", price=price, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    cart_service.apply_coupon(db_session, cart, code=coupon_code, customer_id=customer.id)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )
    db_session.commit()
    db_session.refresh(order)
    return order


def test_create_coupon_response_includes_created_at(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/coupons",
        json={"code": "WELCOME50", "discount_type": "flat", "value": 50, "per_user_limit": 1},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["code"] == "WELCOME50"
    assert "created_at" in body and body["created_at"]


def test_update_coupon_audit_records_before_snapshot(client, db_session):
    """A pentest pass found this recorded only `after` — a coupon's
    expiry, usage limits, and active flag could all change with nothing
    showing what they used to be."""
    token = _staff_token(db_session, phone="+919222200201")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/coupons",
        json={"code": "BEFORECHECK", "discount_type": "flat", "value": 50, "usage_limit": 100, "per_user_limit": 1},
        headers=headers,
    )
    coupon_id = resp.json()["id"]

    resp = client.patch(f"/api/v1/coupons/{coupon_id}", json={"usage_limit": 10, "is_active": False}, headers=headers)
    assert resp.status_code == 200, resp.text

    from app.modules.audit.models import AuditLog

    row = db_session.query(AuditLog).filter_by(entity_type="coupon", action="coupon.update", entity_id=coupon_id).one()
    assert row.before_value_json is not None
    assert '"usage_limit": 100' in row.before_value_json
    assert '"is_active": true' in row.before_value_json


def test_list_coupons_includes_created_at_and_is_newest_first(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    client.post("/api/v1/coupons", json={"code": "FIRST10", "discount_type": "percent", "value": 10}, headers=headers)
    client.post("/api/v1/coupons", json={"code": "SECOND10", "discount_type": "percent", "value": 10}, headers=headers)

    resp = client.get("/api/v1/coupons", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    codes = [c["code"] for c in body]
    assert codes.index("SECOND10") < codes.index("FIRST10")
    assert all("created_at" in c and c["created_at"] for c in body)


def test_analytics_reflects_a_real_redemption(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    client.post(
        "/api/v1/coupons",
        json={"code": "SAVE100", "discount_type": "flat", "value": 100, "per_user_limit": 1},
        headers=headers,
    )
    order = _place_order_with_coupon(db_session, coupon_code="SAVE100")
    assert order.discount == 100.0  # the real per-order discount this analytics endpoint must sum

    resp = client.get("/api/v1/coupons/analytics", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["total_discount_given"] == 100.0
    assert body["top_coupon"] == {"code": "SAVE100", "redemptions": 1}
    assert len(body["redemption_trend"]) == 7  # default trend_days
    assert sum(p["redemptions"] for p in body["redemption_trend"]) == 1
    assert body["discount_type_breakdown"] == [{"discount_type": "flat", "redemptions": 1}]


def test_analytics_trend_days_is_configurable(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/coupons/analytics", params={"trend_days": 30}, headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()["redemption_trend"]) == 30


def test_analytics_with_no_redemptions_yet_has_no_fabricated_top_coupon(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/coupons/analytics", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["top_coupon"] is None
    assert body["total_discount_given"] == 0.0
    assert body["discount_type_breakdown"] == []
