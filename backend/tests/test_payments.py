"""Payments — Master Plan WP06-T32/T33/T34/T36 done-when checks."""
import json

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.payments import service as payment_service
from app.modules.payments.models import Payment, PaymentStatus, PaymentType
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn


def _make_customer(db_session, phone="+919444400001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_product(db_session, price=1000, stock=5, slug="item"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )


def _place_prepaid_order(db_session, customer, product, qty=1) -> Order:
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti"))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="prepaid",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )


def _captured_webhook(razorpay_order_id: str, amount_paise: int, razorpay_payment_id: str = "pay_1") -> bytes:
    # `amount_paise` is required (no default) rather than a convenient
    # placeholder — the whole point of the amount-mismatch fix is that
    # this value is checked, so a test helper that silently supplied a
    # plausible-looking default could hide a real regression there.
    return json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": razorpay_payment_id, "order_id": razorpay_order_id,
                        "status": "captured", "amount": amount_paise,
                    }
                }
            },
        }
    ).encode()


def _failed_webhook(razorpay_order_id: str) -> bytes:
    return json.dumps(
        {
            "event": "payment.failed",
            "payload": {"payment": {"entity": {"id": "pay_failed", "order_id": razorpay_order_id, "status": "failed"}}},
        }
    ).encode()


def test_T32_order_id_round_trips(db_session, fake_gateway):
    customer = _make_customer(db_session)
    product = _seed_product(db_session)
    order = _place_prepaid_order(db_session, customer, product)

    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.razorpay_order_id == result.razorpay_order_id
    assert result.razorpay_order_id == fake_gateway.created_orders[0].gateway_order_id


def test_PAY_1_order_confirmed_only_by_webhook_not_by_create_order_call(db_session, fake_gateway):
    customer = _make_customer(db_session)
    product = _seed_product(db_session)
    order = _place_prepaid_order(db_session, customer, product)
    assert order.status == OrderStatus.PLACED

    payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    db_session.refresh(order)
    assert order.status == OrderStatus.PLACED  # merely creating the gateway order confirms nothing


def test_PAY_1_webhook_confirms_order_and_clears_cart(db_session, fake_gateway):
    customer = _make_customer(db_session)
    product = _seed_product(db_session, stock=5)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    order = _place_prepaid_order(db_session, customer, product)
    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    payment_service.handle_webhook_event(
        db_session, gateway=fake_gateway,
        payload_body=_captured_webhook(result.razorpay_order_id, result.amount_paise), signature="x",
    )

    db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.status == PaymentStatus.PAID
    db_session.refresh(cart)
    assert cart.items == []


def test_PAY_2_replayed_webhook_is_a_no_op(db_session, fake_gateway):
    customer = _make_customer(db_session)
    product = _seed_product(db_session, stock=5)
    order = _place_prepaid_order(db_session, customer, product)
    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    body = _captured_webhook(result.razorpay_order_id, result.amount_paise)
    payment_service.handle_webhook_event(db_session, gateway=fake_gateway, payload_body=body, signature="x")
    # Replay the exact same delivery.
    payment_service.handle_webhook_event(db_session, gateway=fake_gateway, payload_body=body, signature="x")

    from app.modules.payments.models import WebhookLog

    logs = db_session.execute(select(WebhookLog)).scalars().all()
    assert len(logs) == 1  # the second insert attempt hit the unique constraint and was swallowed

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.status == PaymentStatus.PAID  # not double-processed into some other state


def test_invalid_signature_rejected(db_session, fake_gateway):
    fake_gateway.signature_valid = False
    customer = _make_customer(db_session)
    product = _seed_product(db_session)
    order = _place_prepaid_order(db_session, customer, product)
    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        payment_service.handle_webhook_event(
            db_session, gateway=fake_gateway,
            payload_body=_captured_webhook(result.razorpay_order_id, result.amount_paise), signature="bad",
        )
    assert exc_info.value.status_code == 400


def test_PAY_3_failed_payment_retains_cart_and_order_stays_placed(db_session, fake_gateway):
    customer = _make_customer(db_session)
    product = _seed_product(db_session, stock=5)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    order = _place_prepaid_order(db_session, customer, product)
    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    payment_service.handle_webhook_event(
        db_session, gateway=fake_gateway, payload_body=_failed_webhook(result.razorpay_order_id), signature="x"
    )

    db_session.refresh(order)
    assert order.status == OrderStatus.PLACED  # never confirmed
    db_session.refresh(cart)
    assert len(cart.items) == 1  # cart contents retained for a retry

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.status == PaymentStatus.FAILED

    # A clear retry path: create-order can be called again for the same order.
    retry = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    assert retry.razorpay_order_id != result.razorpay_order_id


def test_PAY_5_token_advance_toggle_on_requires_gateway_payment(db_session, fake_gateway):
    settings_service.update_settings(
        db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=True, cod_token_advance_amount=50)
    )
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501"))
    customer = _make_customer(db_session)
    product = _seed_product(db_session, price=1000, stock=5)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)

    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )

    assert order.status == OrderStatus.PLACED  # not confirmed yet — token payment still pending

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.payment_type == PaymentType.COD_TOKEN_ADVANCE
    assert float(payment.amount) == 50.0  # the token amount, not the full order total

    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    payment_service.handle_webhook_event(
        db_session, gateway=fake_gateway,
        payload_body=_captured_webhook(result.razorpay_order_id, result.amount_paise), signature="x",
    )
    db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED


def test_PAY_5_token_advance_toggle_off_skips_gateway_entirely(db_session, fake_gateway):
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=False))
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501"))
    customer = _make_customer(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="item2")
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)

    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )

    assert order.status == OrderStatus.CONFIRMED  # straight through, no gateway involved
    assert fake_gateway.created_orders == []


# --- MEDIUM (pentest follow-up): changing the COD advance setting must ---
# --- not retroactively block an already-placed order's own payment -------


def test_changing_cod_token_advance_amount_does_not_block_an_existing_order(db_session, fake_gateway):
    """A pentest pass found `create_payment_order` recomputed its
    anti-drift check from the *current* `cod_token_advance_amount`
    setting rather than what was actually frozen onto the order's own
    Payment row at placement — an order placed with a ₹50 advance
    (correctly, from the setting's value at that time) got a 409 on
    payment if the owner later changed the setting to ₹100, even though
    nothing about what this specific order owes had changed."""
    settings_service.update_settings(
        db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=True, cod_token_advance_amount=50)
    )
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501"))
    customer = _make_customer(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="advance-drift")
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)

    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert float(payment.amount) == 50.0

    # The owner changes the advance amount after this order was placed.
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_token_advance_amount=100))

    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    assert result.amount_paise == 5000  # still the order's own frozen ₹50 advance, not the new ₹100 setting


def test_create_payment_order_still_rejects_an_advance_amount_exceeding_payable_total(db_session, fake_gateway):
    """The anti-drift protection itself must still hold: an advance
    payment can never legitimately exceed what the order actually owes,
    regardless of what the live setting says."""
    settings_service.update_settings(
        db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=True, cod_token_advance_amount=50)
    )
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501"))
    customer = _make_customer(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="advance-overcharge")
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)

    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    payment.amount = 2000  # tampered/drifted to exceed the ₹1000 order total
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    assert exc_info.value.status_code == 409


# --- RazorpayGateway itself (not FakePaymentGateway) — Master Plan F4 ------
# Caught for real while verifying the frontend's payment-initiation error
# handling against a live backend with no real Razorpay credentials
# configured: a 401 from Razorpay's own API was propagating as an
# unhandled httpx.HTTPStatusError, surfacing to the shopper as a bare 500
# with no JSON body. These exercise the real gateway class directly
# (every other test in this file uses the fake), monkeypatching
# `httpx.post` as a module attribute — the same reason gateway.py calls
# `httpx.post(...)` rather than `from httpx import post`.


def _fake_401_response(*_args, **_kwargs) -> httpx.Response:
    request = httpx.Request("POST", "https://api.razorpay.com/v1/orders")
    return httpx.Response(401, request=request, json={"error": {"description": "Authentication failed"}})


def test_razorpay_gateway_create_order_wraps_http_errors(monkeypatch):
    from app.modules.payments.gateway import RazorpayGateway

    monkeypatch.setattr(httpx, "post", _fake_401_response)
    gateway = RazorpayGateway(key_id="bad", key_secret="bad", webhook_secret="whatever")

    with pytest.raises(HTTPException) as exc_info:
        gateway.create_order(amount_rupees=100.0, receipt="order123")
    # A 401 means wrong keys — a permanent operator problem, reported as 503
    # rather than the retry-later 502 (see gateway._raise_gateway_error).
    assert exc_info.value.status_code == 503


def test_razorpay_gateway_refund_wraps_http_errors(monkeypatch):
    from app.modules.payments.gateway import RazorpayGateway

    monkeypatch.setattr(httpx, "post", _fake_401_response)
    gateway = RazorpayGateway(key_id="bad", key_secret="bad", webhook_secret="whatever")

    with pytest.raises(HTTPException) as exc_info:
        gateway.refund_payment(payment_id="pay_123", amount_rupees=100.0)
    assert exc_info.value.status_code == 503


# --- HIGH (pentest): an unconfigured webhook secret must fail closed -------
#
# `RAZORPAY_WEBHOOK_SECRET` defaults to "" (config.py) and is blank in
# .env.example. With an empty key, HMAC is still a well-defined function
# anyone can compute — an attacker who knows the payload can produce the
# exact digest the old code would accept as "proof this came from
# Razorpay." A forged payment.captured webhook would then confirm a real
# order and clear the cart with no payment ever made.


def _hmac_hex(secret: str, body: bytes) -> str:
    import hashlib
    import hmac

    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_razorpay_gateway_rejects_forged_webhook_when_secret_is_unconfigured():
    from app.modules.payments.gateway import RazorpayGateway

    gateway = RazorpayGateway(key_id="whatever", key_secret="whatever", webhook_secret="")
    forged_payload = _captured_webhook("order_attacker_controls", 100000)

    # The exploit as it actually worked before the fix: sign with the
    # same empty key the server itself would use — the two computed
    # digests are identical, so this signature used to verify as valid.
    forged_signature = _hmac_hex("", forged_payload)

    assert gateway.verify_webhook_signature(payload_body=forged_payload, signature=forged_signature) is False


def test_razorpay_gateway_still_verifies_correctly_with_a_real_secret():
    from app.modules.payments.gateway import RazorpayGateway

    gateway = RazorpayGateway(key_id="whatever", key_secret="whatever", webhook_secret="real-secret-value")
    body = _captured_webhook("order_123", 100000)

    valid_signature = _hmac_hex("real-secret-value", body)
    assert gateway.verify_webhook_signature(payload_body=body, signature=valid_signature) is True

    wrong_signature = _hmac_hex("attacker-guessed-secret", body)
    assert gateway.verify_webhook_signature(payload_body=body, signature=wrong_signature) is False


def test_webhook_with_unconfigured_secret_cannot_confirm_an_order(db_session):
    """End-to-end through handle_webhook_event, using the real
    RazorpayGateway rather than the test fake, so the fix is proven at
    the same layer the exploit would actually hit in production."""
    from app.modules.payments.gateway import RazorpayGateway

    gateway = RazorpayGateway(key_id="whatever", key_secret="whatever", webhook_secret="")

    customer = _make_customer(db_session)
    product = _seed_product(db_session)
    order = _place_prepaid_order(db_session, customer, product)

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    payment.razorpay_order_id = "order_forged_target"
    db_session.commit()

    forged_body = _captured_webhook("order_forged_target", int(round(float(payment.amount) * 100)))
    forged_signature = _hmac_hex("", forged_body)

    with pytest.raises(HTTPException) as exc_info:
        payment_service.handle_webhook_event(
            db_session, gateway=gateway, payload_body=forged_body, signature=forged_signature
        )
    assert exc_info.value.status_code == 400

    db_session.refresh(order)
    assert order.status == OrderStatus.PLACED  # never confirmed by the forged event


# --- MEDIUM (pentest follow-up): a validly-signed but wrong-amount --------
# --- payment.captured must not auto-confirm the order ---------------------


def test_webhook_under_captured_amount_does_not_confirm_order(db_session, fake_gateway):
    """A pentest pass found the webhook trusted ANY validly-signed
    payment.captured event as full proof of payment, never checking the
    captured amount against what's actually owed. A real (signature-
    valid) delivery reporting less than payment.amount must not confirm
    the order or clear the cart."""
    customer = _make_customer(db_session)
    product = _seed_product(db_session, stock=5)
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    order = _place_prepaid_order(db_session, customer, product)
    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    underpaid_amount = result.amount_paise - 100  # one rupee short
    payment_service.handle_webhook_event(
        db_session, gateway=fake_gateway,
        payload_body=_captured_webhook(result.razorpay_order_id, underpaid_amount), signature="x",
    )

    db_session.refresh(order)
    assert order.status == OrderStatus.PLACED  # not confirmed
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.status != PaymentStatus.PAID
    db_session.refresh(cart)
    assert len(cart.items) == 1  # cart untouched


def test_webhook_matching_amount_still_confirms_order(db_session, fake_gateway):
    """Sanity check alongside the mismatch test above: a correctly
    captured amount must still confirm exactly as before."""
    customer = _make_customer(db_session)
    product = _seed_product(db_session, stock=5)
    order = _place_prepaid_order(db_session, customer, product)
    result = payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)

    payment_service.handle_webhook_event(
        db_session, gateway=fake_gateway,
        payload_body=_captured_webhook(result.razorpay_order_id, result.amount_paise), signature="x",
    )

    db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.status == PaymentStatus.PAID


# --- MEDIUM (pentest follow-up): create_payment_order asserts the --------
# --- payment amount still matches the order before quoting Razorpay ------


def test_create_payment_order_rejects_a_tampered_payment_amount(db_session, fake_gateway):
    """A pentest pass flagged that `payment.amount` — frozen at
    placement — was trusted as-is with no re-check against what the
    order actually owes. Simulates the drift this guards against (no
    live path was found that causes it, but the invariant should hold
    regardless of how `payment.amount` got out of sync)."""
    customer = _make_customer(db_session)
    product = _seed_product(db_session)
    order = _place_prepaid_order(db_session, customer, product)

    payment = db_session.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    payment.amount = float(payment.amount) - 1  # tampered/drifted
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        payment_service.create_payment_order(db_session, order=order, gateway=fake_gateway)
    assert exc_info.value.status_code == 409
    assert fake_gateway.created_orders == []  # never even reached the gateway
