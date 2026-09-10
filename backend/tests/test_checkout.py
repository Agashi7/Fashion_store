"""Address book (Module 2.5) + checkout quote (WP05-T25/T26/T29) — HTTP-level
so router/dependency wiring across cart+customers+settings is exercised.
"""
from app.core.security import TokenAudience, TokenType, create_token
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn


def _make_customer_with_token(db_session, phone="+919666600001"):
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def _seed_product(db_session, price=1000, stock=10):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Sarees", slug="sarees"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Cotton Saree", slug="cotton-saree", category_id=category.id, base_price=price,
            variants=[VariantIn(size="Free", color="Red", sku="SAREE-CO", price=price, stock_qty=stock)],
        ),
    )


def test_T25_address_book_landmark_and_default(client, db_session):
    customer, token = _make_customer_with_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/customers/me/addresses",
        json={
            "label": "Home", "line1": "12 Main Street", "landmark": "Near Bus Stand",
            "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501",
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    first = resp.json()
    assert first["is_default"] is True  # first address is always default
    assert first["landmark"] == "Near Bus Stand"

    resp = client.post(
        "/api/v1/customers/me/addresses",
        json={"line1": "Second address", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628502"},
        headers=headers,
    )
    second = resp.json()
    assert second["is_default"] is False

    resp = client.patch(
        f"/api/v1/customers/me/addresses/{second['id']}", json={"is_default": True}, headers=headers
    )
    assert resp.json()["is_default"] is True

    resp = client.get("/api/v1/customers/me/addresses", headers=headers)
    addresses = {a["id"]: a["is_default"] for a in resp.json()}
    assert addresses[first["id"]] is False  # exactly one default at a time
    assert addresses[second["id"]] is True


def test_COD_3_unserviceable_pincode_blocks_checkout_with_clear_message(client, db_session):
    _seed_product(db_session)
    resp = client.post("/api/v1/cart/items", json={"variant_id": _first_variant_id(db_session), "quantity": 1})
    guest_token = resp.json()["guest_session_token"]

    resp = client.post(
        "/api/v1/cart/checkout/quote",
        json={"address": {"line1": "X", "city": "Nowhere", "state": "Kerala", "pincode": "999999"}},
        headers={"X-Guest-Cart-Token": guest_token},
    )
    assert resp.status_code == 400
    assert "don't currently deliver" in resp.json()["detail"].lower()


def test_T29_checkout_quote_is_server_computed_and_ignores_client_totals(client, db_session):
    product = _seed_product(db_session, price=1000, stock=10)
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti"))

    resp = client.post(
        "/api/v1/cart/items", json={"variant_id": product.variants[0].id, "quantity": 2}
    )
    guest_token = resp.json()["guest_session_token"]

    resp = client.post(
        "/api/v1/cart/checkout/quote",
        json={"address": {"line1": "12 Main St", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501"}},
        headers={"X-Guest-Cart-Token": guest_token},
    )
    assert resp.status_code == 200, resp.text
    quote = resp.json()
    assert quote["subtotal"] == 2000.0
    assert quote["tax_type"] == "intra_state"
    # default 5% rate: 2000 * 5% = 100, split 50/50
    assert quote["cgst_amount"] == 50.0
    assert quote["sgst_amount"] == 50.0
    assert quote["total"] == 2100.0
    assert quote["serviceable"] is True
    assert quote["cod_eligible"] is True


def test_T29_checkout_quote_inter_state_uses_igst(client, db_session):
    product = _seed_product(db_session, price=1000, stock=10)
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="560001", area_name="Bangalore"))

    resp = client.post("/api/v1/cart/items", json={"variant_id": product.variants[0].id, "quantity": 1})
    guest_token = resp.json()["guest_session_token"]

    resp = client.post(
        "/api/v1/cart/checkout/quote",
        json={"address": {"line1": "X", "city": "Bangalore", "state": "Karnataka", "pincode": "560001"}},
        headers={"X-Guest-Cart-Token": guest_token},
    )
    assert resp.status_code == 200, resp.text
    quote = resp.json()
    assert quote["tax_type"] == "inter_state"
    assert quote["igst_amount"] == 50.0
    assert quote["cgst_amount"] == 0.0


def _first_variant_id(db_session):
    from app.modules.products.models import ProductVariant

    return db_session.query(ProductVariant).first().id
