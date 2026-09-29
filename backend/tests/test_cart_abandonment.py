"""Abandoned-cart reminders — Master Plan WP21."""
from datetime import timedelta

import pytest

from app.core.time import utcnow
from app.modules.cart import service as cart_service
from app.modules.cart.models import Cart, CartItem
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn


@pytest.fixture(autouse=True)
def _force_ist_daytime(monkeypatch):
    """F70 — send_abandoned_cart_reminders now no-ops outside a daytime
    IST window (see its own docstring); every test in this file exercises
    the scan's other logic and must not become flaky depending on the
    real wall-clock hour the test suite happens to run at."""
    monkeypatch.setattr(cart_service, "is_ist_daytime", lambda: True)


def _make_customer(db_session, phone="+919444400001", is_active=True, phone_verified=True) -> Customer:
    customer = Customer(
        phone=phone, is_guest=False, is_verified=True, is_active=is_active,
        phone_verified_at=utcnow() if phone_verified else None,
    )
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_variant(db_session, slug="ac"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=1000,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=1000, stock_qty=5)],
        ),
    )
    return product.variants[0]


def _make_cart(db_session, *, customer=None, guest_session_token=None, updated_at=None, last_reminder_sent_at=None):
    cart = Cart(customer_id=customer.id if customer else None, guest_session_token=guest_session_token)
    db_session.add(cart)
    db_session.commit()
    db_session.refresh(cart)
    if updated_at is not None:
        cart.updated_at = updated_at
    cart.last_reminder_sent_at = last_reminder_sent_at
    db_session.commit()
    db_session.refresh(cart)
    return cart


def _add_item(db_session, cart, variant, quantity=1):
    db_session.add(CartItem(cart_id=cart.id, variant_id=variant.id, quantity=quantity))
    db_session.commit()


def test_add_item_bumps_cart_updated_at(db_session):
    customer = _make_customer(db_session, phone="+919444400002")
    variant = _seed_variant(db_session, slug="ac1")
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    old_updated_at = cart.updated_at

    cart = cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)
    assert cart.updated_at >= old_updated_at


def test_guest_cart_without_customer_is_never_reminded(db_session, fake_whatsapp):
    variant = _seed_variant(db_session, slug="ac2")
    cart = _make_cart(db_session, guest_session_token="guest-tok-1", updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []


def test_empty_cart_is_not_reminded(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919444400003")
    _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []


def test_fresh_cart_not_yet_idle_is_not_reminded(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919444400004")
    variant = _seed_variant(db_session, slug="ac3")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow())
    _add_item(db_session, cart, variant)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []


def test_idle_cart_with_items_gets_one_reminder(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919444400005", is_active=True)
    customer.name = "Priya"
    db_session.commit()
    variant = _seed_variant(db_session, slug="ac4")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant, quantity=2)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    db_session.refresh(cart)

    assert sent == 1
    assert cart.last_reminder_sent_at is not None
    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["to_phone"] == customer.phone
    assert fake_whatsapp.sent[0]["template_name"] == "abandoned_cart_reminder"
    assert fake_whatsapp.sent[0]["params"]["customer_name"] == "Priya"
    assert fake_whatsapp.sent[0]["params"]["item_count"] == "1"  # one distinct line item, regardless of quantity


def test_second_scan_does_not_resend_until_cart_changes_again(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919444400006")
    variant = _seed_variant(db_session, slug="ac5")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant)

    first_sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert first_sent == 1

    # Running the scan again immediately (as the beat schedule would every
    # 2 hours) must not re-send: last_reminder_sent_at is now >= updated_at.
    second_sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert second_sent == 0
    assert len(fake_whatsapp.sent) == 1

    # The shopper comes back, touches the cart again, then goes idle once
    # more — this is a new abandonment episode and is eligible again.
    # Modelled directly with timestamps (rather than backdating a real
    # add_item() call) since the real reminder was just sent at "now":
    # the reminder itself happened 20h ago, and the cart was touched
    # again 10h ago (after that reminder, but still past the idle
    # threshold since) — updated_at newer than last_reminder_sent_at is
    # exactly the "changed again since the last reminder" signal.
    db_session.refresh(cart)
    cart.last_reminder_sent_at = utcnow() - timedelta(hours=20)
    cart.updated_at = utcnow() - timedelta(hours=10)
    db_session.commit()

    third_sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert third_sent == 1
    assert len(fake_whatsapp.sent) == 2


def test_inactive_customer_is_skipped(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919444400007", is_active=False)
    variant = _seed_variant(db_session, slug="ac6")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []


# --- N5 pentest fix: an unverified phone must never receive a reminder -----


def test_customer_with_unverified_phone_is_skipped(db_session, fake_whatsapp):
    """A pentest pass found this never checked `phone_verified_at` — an
    account registered by email/password (no OTP step on that path)
    could accumulate a cart and have this reminder texted to whatever
    phone number was typed in, real owner or not. Reproduced through
    registration: register with a stranger's real number, add items,
    go idle."""
    customer = _make_customer(db_session, phone="+919444400009", phone_verified=False)
    variant = _seed_variant(db_session, slug="ac8")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []


def test_whatsapp_opted_out_customer_is_skipped(db_session, fake_whatsapp):
    """F70 — a pentest pass found a customer who explicitly replied STOP
    (whatsapp/service.py's own inbound opt-out webhook, F69) still got
    these — this reminder was never gated on `marketing_consent`, so a
    plain STOP-flips-that-off signal never reached it."""
    from app.core.time import utcnow as _utcnow

    customer = _make_customer(db_session, phone="+919444400099")
    customer.whatsapp_opted_out_at = _utcnow()
    db_session.commit()
    variant = _seed_variant(db_session, slug="ac9")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []


def test_reminder_scan_is_a_no_op_outside_ist_daytime_hours(db_session, fake_whatsapp, monkeypatch):
    """F70 — a pentest pass found the beat schedule (every 2 hours, around
    the clock) lands at IST hours like 1:30am/3:30am. Overrides this
    file's own autouse daytime fixture to prove the off-hours branch."""
    monkeypatch.setattr(cart_service, "is_ist_daytime", lambda: False)
    customer = _make_customer(db_session, phone="+919444400098")
    variant = _seed_variant(db_session, slug="ac10")
    cart = _make_cart(db_session, customer=customer, updated_at=utcnow() - timedelta(hours=10))
    _add_item(db_session, cart, variant)

    sent = cart_service.send_abandoned_cart_reminders(db_session)
    assert sent == 0
    assert fake_whatsapp.sent == []
    db_session.refresh(cart)
    assert cart.last_reminder_sent_at is None  # still eligible for the next in-window scan


def test_guest_cart_merge_into_account_counts_as_activity(db_session):
    customer = _make_customer(db_session, phone="+919444400008")
    variant = _seed_variant(db_session, slug="ac7")

    guest_cart = cart_service.get_or_create_cart(db_session, customer=None, guest_session_token="guest-tok-2")
    cart_service.add_item(db_session, guest_cart, variant_id=variant.id, quantity=1)

    account_cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    account_cart.updated_at = utcnow() - timedelta(hours=10)
    db_session.commit()

    cart_service.merge_guest_cart_into_account(db_session, customer=customer, guest_session_token="guest-tok-2")
    db_session.refresh(account_cart)
    assert account_cart.updated_at > utcnow() - timedelta(hours=1)
