"""HTTP-level smoke test for the orders + payments routers — full guest
checkout flow, prepaid, through the actual HTTP layer including the
Razorpay webhook endpoint."""
import json

from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn


def _seed_product(db_session, price=1000, stock=5):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Sarees", slug="sarees"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Cotton Saree", slug="cotton-saree", category_id=category.id, base_price=price,
            variants=[VariantIn(size="Free", color="Red", sku="SAREE-CO", price=price, stock_qty=stock)],
        ),
    )


def test_guest_cod_checkout_end_to_end(client, db_session):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti"))
    product = _seed_product(db_session)

    resp = client.post("/api/v1/cart/items", json={"variant_id": product.variants[0].id, "quantity": 1})
    guest_token = resp.json()["guest_session_token"]
    headers = {"X-Guest-Cart-Token": guest_token}

    resp = client.post(
        "/api/v1/orders",
        json={
            "delivery_method": "cod",
            "guest_phone": "+919000011111",
            "address": {"line1": "12 Main St", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501"},
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    assert order["status"] == "confirmed"
    assert order["total"] == 1050.0  # 1000 + 5% GST intra-state


def test_guest_prepaid_checkout_and_webhook_confirms(client, db_session, fake_gateway):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti"))
    product = _seed_product(db_session)

    resp = client.post("/api/v1/cart/items", json={"variant_id": product.variants[0].id, "quantity": 1})
    guest_token = resp.json()["guest_session_token"]
    headers = {"X-Guest-Cart-Token": guest_token}

    resp = client.post(
        "/api/v1/orders",
        json={
            "delivery_method": "prepaid",
            "guest_phone": "+919000022222",
            "address": {"line1": "12 Main St", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501"},
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    order_id = resp.json()["id"]
    assert resp.json()["status"] == "placed"

    resp = client.post("/api/v1/payments/create-order", json={"order_id": order_id}, headers=headers)
    assert resp.status_code == 200, resp.text
    razorpay_order_id = resp.json()["razorpay_order_id"]
    amount_paise = resp.json()["amount_paise"]

    webhook_body = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_1", "order_id": razorpay_order_id, "status": "captured", "amount": amount_paise,
                }
            }
        },
    }
    resp = client.post(
        "/api/v1/payments/webhook",
        content=json.dumps(webhook_body),
        headers={"X-Razorpay-Signature": "whatever-the-fake-gateway-accepts-anything"},
    )
    assert resp.status_code == 200, resp.text

    from app.modules.orders.models import Order

    order = db_session.get(Order, order_id)
    assert order.status.value == "confirmed"


# --- F57: wallet redemption at checkout, end to end via HTTP ----------------


def test_authenticated_customer_full_wallet_coverage_skips_payment_entirely(client, db_session):
    from app.core.security import TokenAudience, TokenType, create_token
    from app.modules.customers.models import Customer

    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti"))
    product = _seed_product(db_session, price=1000)

    customer = Customer(phone="+919000033333", is_guest=False, is_verified=True, wallet_balance=2000)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/cart/items", json={"variant_id": product.variants[0].id, "quantity": 1}, headers=headers
    )
    assert resp.status_code in (200, 201), resp.text

    resp = client.post(
        "/api/v1/orders",
        json={
            "delivery_method": "prepaid",
            "address": {"line1": "12 Main St", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501"},
            "wallet_amount": 2000,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    assert order["status"] == "confirmed"  # no gateway step, even though "prepaid" was chosen
    assert order["wallet_amount_used"] == 1050.0  # the full order total, not the requested 2000
    assert order["payment_status"] == "paid"

    # The frontend has nothing to pay, so it never calls create-order —
    # but even if it tried, there's no payment left awaiting.
    resp = client.post("/api/v1/payments/create-order", json={"order_id": order["id"]}, headers=headers)
    assert resp.status_code == 409, resp.text

    resp = client.get("/api/v1/wallet", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["balance"] == 950.0  # 2000 - 1050
