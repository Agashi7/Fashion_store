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


# --- MEDIUM: PATCH bypassed the stock cap POST enforces ----------------------


def test_update_item_quantity_caps_at_available_stock(db_session):
    """The exploit as actually run: POST /cart/items with quantity=999999
    against a stock-1 variant correctly stored 1 — then PATCH quantity=99999
    on that same line stored 99999 outright, no cap at all. Must now cap
    the same way `add_item` does."""
    product = _make_product(db_session, slug="saree-patch-cap")
    variant = product.variants[0]  # stock_qty=5
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)
    item_id = cart.items[0].id

    cart = cart_service.update_item_quantity(db_session, cart, item_id, 99999)
    detail = cart_service.get_cart_detail(db_session, cart)
    assert detail.items[0].quantity == 5  # capped at stock, not 99999


def test_update_item_quantity_rejects_out_of_int4_range_at_the_api(client, db_session):
    """`cart_items.quantity` is a Postgres int4; `quantity=2**31` used to
    bypass Pydantic (no upper bound) and hit `NumericValueOutOfRange` as
    a raw, unauthenticated 500."""
    product = _make_product(db_session, slug="saree-overflow")
    variant = product.variants[0]
    resp = client.post("/api/v1/cart/items", json={"variant_id": variant.id, "quantity": 1})
    cart = resp.json()
    item_id = cart["items"][0]["id"]
    headers = {"X-Guest-Cart-Token": cart["guest_session_token"]}

    resp = client.patch(f"/api/v1/cart/items/{item_id}", json={"quantity": 2**31}, headers=headers)
    assert resp.status_code == 422


# --- MEDIUM: an over-length coupon code crashed with a raw 500 --------------


def test_overlong_coupon_code_rejected_cleanly_not_a_500(client):
    """`carts.coupon_code` is String(50); a 5000-char code used to bypass
    Pydantic (no `max_length`) and crash `POST /cart/coupon` with a raw
    500 on the write, before validation even ran."""
    resp = client.post("/api/v1/cart/coupon", json={"code": "A" * 5000})
    assert resp.status_code == 422


# --- Deactivated variant now surfaces a warning instead of staying silent ---


def test_deactivated_variant_surfaces_a_cart_warning(db_session):
    """A variant staff deactivated after it was added to the cart used to
    show no warning at all (the old check only looked at
    `quantity > stock_qty`), so it looked like a perfectly normal line
    right up until checkout rejected it outright."""
    product = _make_product(db_session, slug="saree-deactivated")
    variant = product.variants[0]
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)

    variant.is_active = False
    db_session.commit()

    detail = cart_service.get_cart_detail(db_session, cart)
    assert detail.items[0].stock_warning == "No longer available"
    assert detail.has_stock_warnings is True


# --- INFO: a sold-out variant could still be added at quantity 1 -----------


def test_add_item_rejects_a_genuinely_sold_out_variant(client, db_session):
    """The old cap floor was `max(stock_qty, 1)`, so a variant with zero
    stock still landed in the cart at quantity 1 — cosmetic (checkout
    already blocked it) but there's no legitimate reason to let a
    shopper add something the store has none of."""
    product = _make_product(db_session, slug="saree-sold-out")
    variant = product.variants[0]
    variant.stock_qty = 0
    db_session.commit()

    resp = client.post("/api/v1/cart/items", json={"variant_id": variant.id, "quantity": 1})
    assert resp.status_code == 400
    assert "out of stock" in resp.json()["detail"].lower()


def test_add_item_to_an_existing_out_of_stock_line_is_a_safe_no_op(db_session):
    """An *existing* line that later goes out of stock is left alone by a
    further `add_item` call — it's not adding anything new, and the
    quantity is never grown past what's really available (0)."""
    product = _make_product(db_session, slug="saree-sold-out-2")
    variant = product.variants[0]
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=2)

    variant.stock_qty = 0
    db_session.commit()

    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=3)
    detail = cart_service.get_cart_detail(db_session, cart)
    assert detail.items[0].quantity == 2  # unchanged, never below what it already had


# --- update_item_quantity must never shrink below the current quantity -----
# --- just because stock has since dropped (a corollary of the F44 cap) ----


def test_update_item_quantity_never_shrinks_below_current_when_out_of_stock(db_session):
    """A PATCH re-submitting the line's own current quantity (or any
    value at/above it) on a line that's since gone out of stock must not
    silently reduce it — only an explicit lower value should shrink it."""
    product = _make_product(db_session, slug="saree-patch-no-shrink")
    variant = product.variants[0]
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=3)
    item_id = cart.items[0].id

    variant.stock_qty = 0
    db_session.commit()

    # Re-submitting the same quantity must be a no-op, not a silent drop to 1.
    cart = cart_service.update_item_quantity(db_session, cart, item_id, 3)
    assert cart_service.get_cart_detail(db_session, cart).items[0].quantity == 3

    # An explicit lower value is still honored.
    cart = cart_service.update_item_quantity(db_session, cart, item_id, 2)
    assert cart_service.get_cart_detail(db_session, cart).items[0].quantity == 2


# --- W1 pentest fix: a withdrawn product must not be sellable via cart -----


def test_add_item_rejects_a_withdrawn_product(client, db_session):
    """A pentest pass found a variant of a withdrawn (Product.is_active
    False) product could still be added directly to a cart by
    variant_id — only `variant.is_active` was ever checked here, and the
    product being pulled from sale/the catalogue said nothing about it."""
    product = _make_product(db_session, slug="saree-withdrawn")
    variant = product.variants[0]
    product.is_active = False
    db_session.commit()

    resp = client.post("/api/v1/cart/items", json={"variant_id": variant.id, "quantity": 1})
    assert resp.status_code == 404, resp.text


def test_withdrawn_product_surfaces_a_cart_warning_on_existing_line(db_session):
    """A line added before its product was withdrawn must warn, the same
    as a deactivated variant does — not stay silent until checkout."""
    product = _make_product(db_session, slug="saree-withdrawn-existing")
    variant = product.variants[0]
    cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)

    product.is_active = False
    db_session.commit()

    detail = cart_service.get_cart_detail(db_session, cart)
    assert detail.items[0].stock_warning == "No longer available"
    assert detail.has_stock_warnings is True
