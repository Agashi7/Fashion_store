"""HTTP-level smoke test for WP16's wishlist endpoints."""
from app.core.security import TokenAudience, TokenType, create_token
from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn


def _customer_with_token(db_session, phone="+919333400001", phone_verified=True):
    # `phone_verified` defaults True so existing tests (which opt into
    # restock/discount alerts) keep representing an OTP-verified
    # customer — see W2's own dedicated unverified-phone test below.
    customer = Customer(
        phone=phone, is_guest=False, is_verified=True, phone_verified_at=utcnow() if phone_verified else None
    )
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def _seed_variant(db_session, slug="wlhttp", price=900, stock=5):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Blue", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )
    return product, product.variants[0]


def test_add_list_and_remove_wishlist_item_via_http(client, db_session):
    customer, token = _customer_with_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    _, variant = _seed_variant(db_session)

    resp = client.post(
        "/api/v1/wishlist", json={"variant_id": variant.id, "notify_on_restock": True}, headers=headers
    )
    assert resp.status_code == 201, resp.text
    wishlist_id = resp.json()["id"]
    assert resp.json()["notify_on_restock"] is True

    resp = client.get("/api/v1/wishlist", headers=headers)
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 1
    assert resp.json()[0]["id"] == wishlist_id

    resp = client.delete(f"/api/v1/wishlist/{wishlist_id}", headers=headers)
    assert resp.status_code == 204

    resp = client.get("/api/v1/wishlist", headers=headers)
    assert resp.json() == []


def test_move_to_cart_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919333400002")
    headers = {"Authorization": f"Bearer {token}"}
    _, variant = _seed_variant(db_session, slug="wlhttp2")

    resp = client.post("/api/v1/wishlist", json={"variant_id": variant.id}, headers=headers)
    wishlist_id = resp.json()["id"]

    resp = client.post(f"/api/v1/wishlist/{wishlist_id}/move-to-cart", json={"quantity": 1}, headers=headers)
    assert resp.status_code == 204, resp.text

    resp = client.get("/api/v1/cart", headers=headers)
    assert resp.status_code == 200, resp.text
    assert any(i["variant_id"] == variant.id for i in resp.json()["items"])

    resp = client.get("/api/v1/wishlist", headers=headers)
    assert resp.json() == []


def test_wishlist_requires_customer_auth(client, db_session):
    resp = client.get("/api/v1/wishlist")
    assert resp.status_code == 401

    resp = client.post("/api/v1/wishlist", json={"variant_id": "x"})
    assert resp.status_code == 401


def test_add_nonexistent_variant_returns_404_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919333400003")
    resp = client.post(
        "/api/v1/wishlist", json={"variant_id": "does-not-exist"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 404


def test_add_with_notify_flags_requires_verified_phone_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919333400004", phone_verified=False)
    headers = {"Authorization": f"Bearer {token}"}
    _, variant = _seed_variant(db_session, slug="wlhttp3")

    resp = client.post(
        "/api/v1/wishlist", json={"variant_id": variant.id, "notify_on_restock": True}, headers=headers
    )
    assert resp.status_code == 400, resp.text

    resp = client.post("/api/v1/wishlist", json={"variant_id": variant.id}, headers=headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["notify_on_restock"] is False


def test_add_withdrawn_product_404s_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919333400005")
    headers = {"Authorization": f"Bearer {token}"}
    product, variant = _seed_variant(db_session, slug="wlhttp4")
    product.is_active = False
    db_session.commit()

    resp = client.post("/api/v1/wishlist", json={"variant_id": variant.id}, headers=headers)
    assert resp.status_code == 404, resp.text


def test_re_add_returns_200_and_preserves_flags_via_http(client, db_session):
    """A pentest pass found re-saving an already-wishlisted item always
    answered 201 (even though it only updated flags on an existing row)
    and silently reset any previously-on alert to off when the flags
    were omitted from the request."""
    customer, token = _customer_with_token(db_session, phone="+919333400006")
    headers = {"Authorization": f"Bearer {token}"}
    _, variant = _seed_variant(db_session, slug="wlhttp5")

    resp = client.post(
        "/api/v1/wishlist", json={"variant_id": variant.id, "notify_on_restock": True}, headers=headers
    )
    assert resp.status_code == 201, resp.text

    resp2 = client.post("/api/v1/wishlist", json={"variant_id": variant.id}, headers=headers)
    assert resp2.status_code == 200, resp2.text
    assert resp2.json()["notify_on_restock"] is True  # preserved, not silently reset to False
