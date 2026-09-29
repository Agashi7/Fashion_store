"""Wishlist — Master Plan WP16: model + endpoints (Module 1.8), restock/
discount alerts.
"""
import pytest
from fastapi import HTTPException

from app.core.time import utcnow
from app.modules.cart import service as cart_service
from app.modules.compliance.service import anonymize_customer
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products import stock as stock_service
from app.modules.products.models import ProductVariant
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn, VariantUpdateIn
from app.modules.wishlist import service as wishlist_service
from app.modules.wishlist.models import Wishlist
from app.modules.wishlist.schemas import WishlistAddIn


def _make_customer(db_session, phone="+919333300001") -> Customer:
    # `phone_verified_at` set here so every pre-existing test in this file
    # represents an OTP-verified customer, same as before this column
    # existed — the unverified-phone path gets its own dedicated tests
    # below (see the W2 pentest-fix block).
    customer = Customer(phone=phone, is_guest=False, is_verified=True, phone_verified_at=utcnow())
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_variant(db_session, price=1000, stock=5, slug="wl"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )
    return product, product.variants[0]


def _adjust_stock_and_alert(db_session, variant_id, delta):
    """F69 — `adjust_stock` no longer fires the restock alert itself (see
    products/stock.py's own comment); mirrors what
    products/router.py::adjust_variant_stock now does explicitly, after
    its own commit, so these tests keep exercising the real crossing-
    detection + alert-sending path rather than just the stock math.
    F70 — `adjust_stock` now returns `(variant, stock_before)`, the
    authoritative locked-read value, rather than the caller re-deriving
    it via its own separate unlocked read."""
    variant, stock_before = stock_service.adjust_stock(db_session, variant_id, delta=delta)
    if stock_before == 0 and variant.stock_qty > 0:
        wishlist_service.notify_restock_alerts(db_session, variant)
    return variant


def _update_variant_and_alert(db_session, variant_id, payload):
    """F69 — `update_variant` no longer fires the discount alert itself;
    mirrors products/router.py::update_variant's own post-commit call."""
    price_before = float(db_session.get(ProductVariant, variant_id).price)
    variant = product_service.update_variant(db_session, variant_id, payload)
    if payload.price is not None and payload.price < price_before:
        wishlist_service.notify_discount_alerts(db_session, variant, new_price=float(variant.price))
    return variant


def test_add_to_wishlist_creates_entry(db_session):
    customer = _make_customer(db_session)
    _, variant = _seed_variant(db_session, slug="wl1")

    item, created = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id,
        payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True),
    )
    assert created is True
    assert item.customer_id == customer.id
    assert item.variant_id == variant.id
    assert item.notify_on_restock is True
    assert item.notify_on_discount is False


def test_add_to_wishlist_is_idempotent_upserts_flags(db_session):
    customer = _make_customer(db_session, phone="+919333300002")
    _, variant = _seed_variant(db_session, slug="wl2")

    first, first_created = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=False)
    )
    second, second_created = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )
    assert first_created is True
    assert second_created is False  # updated the existing row, not a new save
    assert first.id == second.id
    assert db_session.query(Wishlist).filter_by(customer_id=customer.id).count() == 1
    assert second.notify_on_restock is True


def test_add_nonexistent_variant_404s(db_session):
    customer = _make_customer(db_session, phone="+919333300003")
    with pytest.raises(HTTPException) as exc_info:
        wishlist_service.add_to_wishlist(
            db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id="does-not-exist")
        )
    assert exc_info.value.status_code == 404


def test_remove_from_wishlist(db_session):
    customer = _make_customer(db_session, phone="+919333300004")
    _, variant = _seed_variant(db_session, slug="wl3")
    item, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    wishlist_service.remove_from_wishlist(db_session, customer_id=customer.id, wishlist_id=item.id)
    assert db_session.get(Wishlist, item.id) is None


def test_remove_someone_elses_item_404s(db_session):
    owner = _make_customer(db_session, phone="+919333300005")
    other = _make_customer(db_session, phone="+919333300006")
    _, variant = _seed_variant(db_session, slug="wl4")
    item, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=owner.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    with pytest.raises(HTTPException) as exc_info:
        wishlist_service.remove_from_wishlist(db_session, customer_id=other.id, wishlist_id=item.id)
    assert exc_info.value.status_code == 404


def test_list_wishlist_includes_product_details_and_in_stock(db_session):
    customer = _make_customer(db_session, phone="+919333300007")
    product, variant = _seed_variant(db_session, slug="wl5", price=750, stock=3)
    wishlist_service.add_to_wishlist(db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id))

    items = wishlist_service.list_wishlist(db_session, customer.id)
    assert len(items) == 1
    assert items[0].product_name == product.name
    assert items[0].product_slug == product.slug
    assert items[0].price == 750
    assert items[0].in_stock is True


def test_move_to_cart_adds_item_and_removes_wishlist_entry(db_session):
    customer = _make_customer(db_session, phone="+919333300008")
    _, variant = _seed_variant(db_session, slug="wl6")
    item, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)

    wishlist_service.move_to_cart(db_session, customer_id=customer.id, wishlist_id=item.id, cart=cart, quantity=2)

    cart_detail = cart_service.get_cart_detail(db_session, cart, customer_id=customer.id)
    assert any(i.variant_id == variant.id and i.quantity == 2 for i in cart_detail.items)
    assert db_session.get(Wishlist, item.id) is None


def test_move_to_cart_someone_elses_item_404s(db_session):
    owner = _make_customer(db_session, phone="+919333300009")
    other = _make_customer(db_session, phone="+919333300010")
    _, variant = _seed_variant(db_session, slug="wl7")
    item, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=owner.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    other_cart = cart_service.get_or_create_cart(db_session, customer=other, guest_session_token=None)
    with pytest.raises(HTTPException) as exc_info:
        wishlist_service.move_to_cart(
            db_session, customer_id=other.id, wishlist_id=item.id, cart=other_cart, quantity=1
        )
    assert exc_info.value.status_code == 404


def test_restock_alert_fires_on_zero_to_positive_transition(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300011")
    _, variant = _seed_variant(db_session, slug="wl8", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)

    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "wishlist_back_in_stock"
    assert fake_whatsapp.sent[0]["to_phone"] == customer.phone


def test_restock_alert_not_fired_when_flag_off(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300012")
    _, variant = _seed_variant(db_session, slug="wl9", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=False)
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)

    assert fake_whatsapp.sent == []


def test_restock_alert_not_fired_without_crossing_zero(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300013")
    _, variant = _seed_variant(db_session, slug="wl10", stock=5)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)  # 5 -> 10, never touched zero

    assert fake_whatsapp.sent == []


def test_discount_alert_fires_on_price_drop(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300014")
    _, variant = _seed_variant(db_session, slug="wl11", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=True)
    )

    _update_variant_and_alert(db_session, variant.id, VariantUpdateIn(price=800))

    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "wishlist_price_drop"


def test_discount_alert_not_fired_on_price_increase(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300015")
    _, variant = _seed_variant(db_session, slug="wl12", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=True)
    )

    _update_variant_and_alert(db_session, variant.id, VariantUpdateIn(price=1200))

    assert fake_whatsapp.sent == []


def test_discount_alert_not_fired_when_flag_off(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300016")
    _, variant = _seed_variant(db_session, slug="wl13", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=False)
    )

    _update_variant_and_alert(db_session, variant.id, VariantUpdateIn(price=500))

    assert fake_whatsapp.sent == []


# --- W1/W2/W3 pentest fixes -------------------------------------------------

def test_add_withdrawn_product_404s(db_session):
    """A pentest pass found a variant of a withdrawn (Product.is_active
    False) product could still be wishlisted, leaking its name/price and
    letting it be bought via move-to-cart."""
    customer = _make_customer(db_session, phone="+919333300017")
    product, variant = _seed_variant(db_session, slug="wl14")
    product.is_active = False
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        wishlist_service.add_to_wishlist(
            db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
        )
    assert exc_info.value.status_code == 404


def test_list_shows_withdrawn_product_as_out_of_stock(db_session):
    """An item wishlisted before its product was withdrawn stays listed
    (so the shopper can see/remove it) but must not claim in_stock."""
    customer = _make_customer(db_session, phone="+919333300018")
    product, variant = _seed_variant(db_session, slug="wl15")
    wishlist_service.add_to_wishlist(db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id))
    product.is_active = False
    db_session.commit()

    items = wishlist_service.list_wishlist(db_session, customer.id)
    assert len(items) == 1
    assert items[0].in_stock is False


def test_restock_alert_skipped_for_withdrawn_product(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300019")
    product, variant = _seed_variant(db_session, slug="wl16", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )
    product.is_active = False
    db_session.commit()

    _adjust_stock_and_alert(db_session, variant.id, 5)

    assert fake_whatsapp.sent == []


def test_add_with_notify_flags_requires_verified_phone(db_session):
    """A pentest pass found email/password sign-up marks an account
    verified on any caller-supplied phone with no OTP — letting an
    attacker opt a stranger's real number into these alerts. Only a
    phone actually OTP-verified (phone_verified_at set) may opt in."""
    customer = Customer(phone="+919333300020", is_guest=False, is_verified=True)  # no phone_verified_at
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    _, variant = _seed_variant(db_session, slug="wl17")

    with pytest.raises(HTTPException) as exc_info:
        wishlist_service.add_to_wishlist(
            db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
        )
    assert exc_info.value.status_code == 400

    # Saving without the notify flags still works for an unverified phone.
    item, created = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    assert created is True
    assert item.notify_on_restock is False


def test_restock_alert_skipped_for_unverified_phone_even_if_flag_set(db_session, fake_whatsapp):
    """Defence in depth: a row that somehow already has the flag set
    (e.g. from before this fix) must not fire either — rechecked at
    send time, not just at opt-in time."""
    customer = Customer(phone="+919333300021", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    _, variant = _seed_variant(db_session, slug="wl18", stock=0)
    db_session.add(Wishlist(customer_id=customer.id, variant_id=variant.id, notify_on_restock=True))
    db_session.commit()

    _adjust_stock_and_alert(db_session, variant.id, 5)

    assert fake_whatsapp.sent == []


def test_restock_alert_skipped_for_anonymised_customer(db_session, fake_whatsapp):
    """A pentest pass found a DPDP-deleted (anonymised) customer's
    wishlist rows survive `anonymize_customer` and kept firing alerts to
    the synthetic placeholder phone afterward."""
    customer = _make_customer(db_session, phone="+919333300022")
    _, variant = _seed_variant(db_session, slug="wl19", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )
    anonymize_customer(db_session, customer)
    db_session.commit()

    _adjust_stock_and_alert(db_session, variant.id, 5)

    assert fake_whatsapp.sent == []


# --- Lower-severity findings, fixed on request -----------------------------

def test_re_add_without_notify_flags_preserves_existing_alert_settings(db_session):
    """A pentest pass found re-saving an already-wishlisted item without
    the notify flags (e.g. a bare `{"variant_id": "..."}`) silently
    turned a previously-on alert off — the old `bool = False` default
    was indistinguishable from "explicitly turn this off". Omitting a
    flag entirely must leave it as it was."""
    customer = _make_customer(db_session, phone="+919333300023")
    _, variant = _seed_variant(db_session, slug="wl20")
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id,
        payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True, notify_on_discount=True),
    )

    item, created = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    assert created is False
    assert item.notify_on_restock is True
    assert item.notify_on_discount is True

    # An explicit False still turns it off.
    item2, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id,
        payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=False),
    )
    assert item2.notify_on_restock is False
    assert item2.notify_on_discount is True  # untouched — still omitted


def test_add_to_wishlist_survives_a_concurrent_insert_race(db_session, monkeypatch):
    """A pentest pass found `add_to_wishlist` was a plain
    check-then-insert: two concurrent adds of the same
    never-before-wishlisted variant could both pass the "does it exist"
    check and both attempt the insert, and the loser hit the unique
    constraint as a raw, unhandled 500. Simulated here by inserting a
    competing row for the same (customer_id, variant_id) *after* this
    call's own existence check has already run but *before* its insert —
    the exact interleaving two real concurrent requests would race into
    on Postgres's row-level locking."""
    from app.modules.wishlist import service as wl_service

    customer = _make_customer(db_session, phone="+919333300024")
    _, variant = _seed_variant(db_session, slug="wl21")

    real_existing_entry = wl_service._existing_entry
    calls = {"n": 0}

    def racing_existing_entry(db, *, customer_id, variant_id):
        calls["n"] += 1
        result = real_existing_entry(db, customer_id=customer_id, variant_id=variant_id)
        if calls["n"] == 1:
            # Simulate a concurrent request's insert landing in between
            # this call's own existence check and its own insert attempt.
            db.add(Wishlist(customer_id=customer_id, variant_id=variant_id, notify_on_restock=True))
            db.flush()
        return result

    monkeypatch.setattr(wl_service, "_existing_entry", racing_existing_entry)

    item, created = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    assert created is False  # lost the race — treated as an update, not a crash
    assert item.notify_on_restock is True  # the "winning" concurrent row's flag, untouched
    assert db_session.query(Wishlist).filter_by(customer_id=customer.id, variant_id=variant.id).count() == 1


def test_wishlist_size_is_capped(db_session):
    customer = _make_customer(db_session, phone="+919333300025")
    original_cap = wishlist_service._MAX_WISHLIST_ITEMS
    wishlist_service._MAX_WISHLIST_ITEMS = 2
    try:
        for i in range(2):
            _, variant = _seed_variant(db_session, slug=f"wl22-{i}")
            _, created = wishlist_service.add_to_wishlist(
                db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
            )
            assert created is True

        _, one_too_many = _seed_variant(db_session, slug="wl22-overflow")
        with pytest.raises(HTTPException) as exc_info:
            wishlist_service.add_to_wishlist(
                db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=one_too_many.id)
            )
        assert exc_info.value.status_code == 400
    finally:
        wishlist_service._MAX_WISHLIST_ITEMS = original_cap


def test_wishlist_size_cap_does_not_block_updating_an_existing_item(db_session):
    """The cap only applies to a genuinely new row — a full wishlist must
    still be editable (e.g. toggling an existing item's alert flags)."""
    customer = _make_customer(db_session, phone="+919333300026")
    original_cap = wishlist_service._MAX_WISHLIST_ITEMS
    wishlist_service._MAX_WISHLIST_ITEMS = 1
    try:
        _, variant = _seed_variant(db_session, slug="wl23")
        wishlist_service.add_to_wishlist(
            db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
        )
        item, created = wishlist_service.add_to_wishlist(
            db_session, customer_id=customer.id,
            payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True),
        )
        assert created is False
        assert item.notify_on_restock is True
    finally:
        wishlist_service._MAX_WISHLIST_ITEMS = original_cap


def test_restock_alert_fires_after_order_cancellation_restocks_a_sold_out_variant(db_session, fake_whatsapp):
    """A pentest pass found `_restock_cancelled_order`
    (orders/service.py) restocked a cancelled order's variants directly
    without ever calling `notify_restock_alerts` — unlike a manual
    `adjust_stock`, so a shopper waiting on a variant that only came
    back into stock via a cancellation never heard about it."""
    from app.modules.cart import service as cart_service
    from app.modules.orders import service as order_service
    from app.modules.orders.models import OrderStatus
    from app.modules.orders.schemas import PlaceOrderIn
    from app.modules.settings import service as settings_service
    from app.modules.settings.schemas import ServiceablePincodeIn

    settings_service.create_pincode(
        db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti", cod_enabled=True)
    )
    buyer = _make_customer(db_session, phone="+919333300027")
    product, variant = _seed_variant(db_session, slug="wl24", stock=1)
    cart = cart_service.get_or_create_cart(db_session, customer=buyer, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=buyer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="12 Main St", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )
    assert db_session.get(ProductVariant, variant.id).stock_qty == 0  # sold out

    watcher = _make_customer(db_session, phone="+919333300028")
    wishlist_service.add_to_wishlist(
        db_session, customer_id=watcher.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    fake_whatsapp.sent.clear()  # drop the order-confirmation send from place_order above
    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED, staff_id=None)
    # F69 — transition_order_status no longer fires the alert itself (a
    # rollback after this point, before the caller's own commit, used to
    # leave a shopper told about a restock that was never saved); it now
    # only stashes which variants crossed 0 -> positive, for the caller
    # to notify after its own commit — see self_service_cancel /
    # orders/router.py::admin_update_status, mirrored here directly.
    restocked_variant_ids = getattr(order, "_pending_restock_variant_ids", None) or []
    db_session.commit()
    for restocked_variant_id in restocked_variant_ids:
        wishlist_service.notify_restock_alerts(db_session, db_session.get(ProductVariant, restocked_variant_id))

    restock_sends = [s for s in fake_whatsapp.sent if s["template_name"] == "wishlist_back_in_stock"]
    assert len(restock_sends) == 1
    assert restock_sends[0]["to_phone"] == watcher.phone


# --- Move-to-cart no-op fix + alert cooldown/failure-isolation fixes -------

def test_move_to_cart_rejects_a_silent_no_op_and_keeps_the_wishlist_entry(db_session):
    """A pentest pass found this deleted the wishlist entry even when
    `add_item`'s existing-line branch was a no-op (the cart already
    holds this variant at the full available stock) — the shopper lost
    the saved item and got nothing added to the cart in exchange."""
    customer = _make_customer(db_session, phone="+919333300029")
    _, variant = _seed_variant(db_session, slug="wl25", stock=2)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=2)  # cart already at full stock

    item, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )

    with pytest.raises(HTTPException) as exc_info:
        wishlist_service.move_to_cart(db_session, customer_id=customer.id, wishlist_id=item.id, cart=cart, quantity=1)
    assert exc_info.value.status_code == 400

    assert db_session.get(Wishlist, item.id) is not None  # not deleted — nothing was actually moved
    cart_detail = cart_service.get_cart_detail(db_session, cart, customer_id=customer.id)
    assert cart_detail.items[0].quantity == 2  # unchanged


def test_move_to_cart_still_works_when_it_actually_adds_something(db_session):
    """Regression: a partial add (capped below the requested quantity by
    available stock) still counts as progress and completes normally —
    only a genuine zero-progress no-op is rejected."""
    customer = _make_customer(db_session, phone="+919333300030")
    _, variant = _seed_variant(db_session, slug="wl26", stock=3)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)  # 1 of 3 in cart already

    item, _ = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )

    cart = wishlist_service.move_to_cart(
        db_session, customer_id=customer.id, wishlist_id=item.id, cart=cart, quantity=10  # more than available
    )

    cart_detail = cart_service.get_cart_detail(db_session, cart, customer_id=customer.id)
    assert cart_detail.items[0].quantity == 3  # capped at stock, not the full requested 10
    assert db_session.get(Wishlist, item.id) is None  # deleted — real progress was made


def test_restock_alert_is_suppressed_within_the_cooldown_window(db_session, fake_whatsapp):
    """A pentest pass found zero suppression at all: a staff member
    toggling a price/stock change back and forth re-spammed every
    opted-in shopper on every single toggle."""
    customer = _make_customer(db_session, phone="+919333300031")
    _, variant = _seed_variant(db_session, slug="wl27", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)  # 0 -> 5: fires
    _adjust_stock_and_alert(db_session, variant.id, -5)  # 5 -> 0
    _adjust_stock_and_alert(db_session, variant.id, 5)  # 0 -> 5 again: suppressed by the cooldown

    restock_sends = [s for s in fake_whatsapp.sent if s["template_name"] == "wishlist_back_in_stock"]
    assert len(restock_sends) == 1


def test_restock_alert_fires_again_once_the_cooldown_expires(db_session, fake_whatsapp):
    """Simulates the cooldown window elapsing by clearing its Redis key
    directly, rather than a 0-second TTL (Redis itself rejects `EX 0` as
    an invalid expire time, in fakeredis and for real)."""
    from app.core.redis import get_redis
    from app.modules.wishlist.service import _ALERT_COOLDOWN_KEY_PREFIX

    customer = _make_customer(db_session, phone="+919333300032")
    _, variant = _seed_variant(db_session, slug="wl28", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)
    _adjust_stock_and_alert(db_session, variant.id, -5)
    get_redis().delete(f"{_ALERT_COOLDOWN_KEY_PREFIX}restock:{customer.id}:{variant.id}")  # window "elapses"
    _adjust_stock_and_alert(db_session, variant.id, 5)

    restock_sends = [s for s in fake_whatsapp.sent if s["template_name"] == "wishlist_back_in_stock"]
    assert len(restock_sends) == 2


def test_discount_alert_has_its_own_independent_cooldown_from_restock(db_session, fake_whatsapp):
    """The two alert kinds must not share a cooldown slot — a shopper who
    gets a restock alert should still get a *separate* discount alert
    for the same variant."""
    customer = _make_customer(db_session, phone="+919333300033")
    _, variant = _seed_variant(db_session, slug="wl29", price=1000, stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id,
        payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True, notify_on_discount=True),
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)
    _update_variant_and_alert(db_session, variant.id, VariantUpdateIn(price=800))

    assert len([s for s in fake_whatsapp.sent if s["template_name"] == "wishlist_back_in_stock"]) == 1
    assert len([s for s in fake_whatsapp.sent if s["template_name"] == "wishlist_price_drop"]) == 1


def test_broker_failure_sending_a_restock_alert_does_not_break_the_stock_adjustment(db_session, monkeypatch):
    """A pentest pass found a broker outage (Redis/Celery unreachable) at
    send time propagated straight up through `adjust_stock`, turning an
    already-committed stock change into a raw 500 for the staff member
    who made it — the stock change had already saved; only the
    notification failed. F69 moved the alert call itself out of
    `adjust_stock` (see its own comment on why), so the guard this test
    checks now lives in `_adjust_stock_and_alert`'s own second step,
    matching what products/router.py does after its commit."""
    from app.modules.wishlist import service as wl_service

    customer = _make_customer(db_session, phone="+919333300034")
    _, variant = _seed_variant(db_session, slug="wl30", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    def boom(**kwargs):
        raise ConnectionError("broker unreachable")

    monkeypatch.setattr(wl_service.send_whatsapp_template, "delay", boom)

    # Must not raise — the stock change is real and already committed by
    # the time the alert send is even attempted.
    updated = _adjust_stock_and_alert(db_session, variant.id, 5)
    assert updated.stock_qty == 5


def test_broker_failure_sending_a_discount_alert_does_not_break_the_price_update(db_session, monkeypatch):
    from app.modules.wishlist import service as wl_service

    customer = _make_customer(db_session, phone="+919333300035")
    _, variant = _seed_variant(db_session, slug="wl31", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=True)
    )

    def boom(**kwargs):
        raise ConnectionError("broker unreachable")

    monkeypatch.setattr(wl_service.send_whatsapp_template, "delay", boom)

    updated = _update_variant_and_alert(db_session, variant.id, VariantUpdateIn(price=500))
    assert float(updated.price) == 500


def test_alert_cooldown_disabled_when_configured_to_zero(db_session, fake_whatsapp, monkeypatch):
    """A deployment setting the cooldown to 0 (meaning "no cooldown")
    must get that behaviour, not a crash — Redis' `SET ... EX` rejects
    a non-positive expiry outright."""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "WISHLIST_ALERT_COOLDOWN_SECONDS", 0)
    customer = _make_customer(db_session, phone="+919333300036")
    _, variant = _seed_variant(db_session, slug="wl32", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    _adjust_stock_and_alert(db_session, variant.id, 5)
    _adjust_stock_and_alert(db_session, variant.id, -5)
    _adjust_stock_and_alert(db_session, variant.id, 5)

    restock_sends = [s for s in fake_whatsapp.sent if s["template_name"] == "wishlist_back_in_stock"]
    assert len(restock_sends) == 2  # cooldown disabled — nothing suppressed, and no crash
