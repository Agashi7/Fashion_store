"""Cart — Master Plan WP05-T22..T24 done-when checks."""
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn


def _make_product(db_session, **overrides):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Women", slug="women"))
    data = dict(
        name="Cotton Saree",
        slug="cotton-saree",
        category_id=category.id,
        base_price=1000,
        variants=[VariantIn(size="Free", color="Red", sku="SAREE-1", price=1000, stock_qty=5)],
    )
    data.update(overrides)
    return product_service.create_product(db_session, ProductCreateIn(**data))


def _make_customer(db_session, phone="+919888800001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def test_T22_cart_survives_lookup_by_guest_token(db_session):
    cart1 = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    token = cart1.guest_session_token
    assert token is not None

    cart2 = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=token)
    assert cart2.id == cart1.id


def test_T22_cart_survives_lookup_by_customer(db_session):
    customer = _make_customer(db_session)
    cart1 = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart2 = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    assert cart1.id == cart2.id


def test_add_item_caps_quantity_at_available_stock(db_session):
    product = _make_product(db_session)
    variant = product.variants[0]  # stock_qty=5
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)

    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=10)
    detail = cart_service.get_cart_detail(db_session, cart)
    assert detail.items[0].quantity == 5


def test_STK_2_warning_shown_before_checkout_not_after(db_session):
    product = _make_product(db_session)
    variant = product.variants[0]
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=3)

    # Stock drops below what's already in the cart (e.g. another customer bought it).
    variant.stock_qty = 1
    db_session.commit()

    warnings = cart_service.validate_stock_before_checkout(db_session, cart)
    assert len(warnings) == 1
    assert "Only 1 left" in warnings[0]


def test_IDN_2_guest_to_account_merge_combines_quantities_up_to_stock(db_session):
    product = _make_product(db_session, slug="saree-2")
    variant = product.variants[0]  # stock 5

    guest_cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    guest_token = guest_cart.guest_session_token
    cart_service.add_item(db_session, guest_cart, variant_id=variant.id, quantity=3)

    customer = _make_customer(db_session, phone="+919888800002")
    account_cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, account_cart, variant_id=variant.id, quantity=4)

    cart_service.merge_guest_cart_into_account(db_session, customer=customer, guest_session_token=guest_token)

    merged = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    detail = cart_service.get_cart_detail(db_session, merged)
    assert len(detail.items) == 1
    assert detail.items[0].quantity == 5  # 3 + 4 = 7, capped at stock (5)

    # The guest cart itself is gone after merging.
    from app.modules.cart.models import Cart

    assert db_session.get(Cart, guest_cart.id) is None


def test_overlong_guest_cart_token_header_rejected_cleanly_not_a_500(client):
    """A pentest pass found `X-Guest-Cart-Token` went straight into a
    `Cart.guest_session_token` String(64) INSERT with no length check —
    an over-length header crashed GET /cart, the store's single most-hit
    endpoint, with a raw *unauthenticated* 500 instead of a 422."""
    resp = client.get("/api/v1/cart", headers={"X-Guest-Cart-Token": "A" * 5000})
    assert resp.status_code == 422


def test_guest_cart_token_at_the_limit_still_works(client):
    """The 64-char bound must not reject a real client's own token."""
    resp = client.get("/api/v1/cart", headers={"X-Guest-Cart-Token": "A" * 64})
    assert resp.status_code == 200
