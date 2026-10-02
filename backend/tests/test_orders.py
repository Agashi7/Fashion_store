"""Orders — Master Plan WP06-T30/T31/T35 done-when checks: IDM-1, COD-1,
COD-2, ORD-1, ORD-4.
"""
import pytest
from fastapi import HTTPException

from app.modules.cart import service as cart_service
from app.modules.coupons.models import Coupon, DiscountType
from app.modules.customers.models import Customer
from app.modules.logistics.models import CODRemittance
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.payments.models import Payment, PaymentStatus, PaymentType
from app.modules.products import service as product_service
from app.modules.products.models import ProductVariant
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn
from app.modules.wallet.models import WalletLedger, WalletTransactionType


def _make_customer(db_session, phone="+919555500001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_product(db_session, price=1000, stock=5, slug="saree"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )


def _seed_pincode(db_session, pincode="628501", cod_enabled=True):
    settings_service.create_pincode(
        db_session, ServiceablePincodeIn(pincode=pincode, area_name="Kovilpatti", cod_enabled=cod_enabled)
    )


def _cart_with_item(db_session, customer, variant, qty=1):
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    return cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)


def _place(db_session, cart, customer, **overrides):
    payload = dict(
        delivery_method="cod",
        address=dict(line1="12 Main St", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
    )
    payload.update(overrides)
    return order_service.place_order(db_session, cart=cart, customer=customer, payload=PlaceOrderIn(**payload))


def test_IDM_1_stock_deducted_and_order_created_atomically(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=2)

    order = _place(db_session, cart, customer)

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 3  # 5 - 2
    assert order.status == OrderStatus.CONFIRMED  # plain COD confirms immediately
    assert len(order.items) == 1


def test_IDM_1_failed_coupon_redemption_rolls_back_stock_deduction(db_session):
    """If the coupon becomes invalid between cart-read and placement, the
    whole transaction rolls back — stock is NOT left decremented."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    # An already-expired coupon applied to the cart.
    from datetime import timedelta

    from app.core.time import utcnow

    coupon = Coupon(code="EXPIRED10", discount_type=DiscountType.PERCENT, value=10, expires_at=utcnow() - timedelta(days=1))
    db_session.add(coupon)
    cart.coupon_code = "EXPIRED10"
    db_session.commit()

    with pytest.raises(HTTPException):
        _place(db_session, cart, customer)

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5  # unchanged — the whole placement rolled back

    assert db_session.query(Order).count() == 0


def test_COD_1_order_value_cap_blocks_cod_and_guides_to_prepaid(db_session):
    _seed_pincode(db_session)
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_max_order_value=500))
    product = _seed_product(db_session, price=1000, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    with pytest.raises(HTTPException) as exc_info:
        _place(db_session, cart, customer)
    assert exc_info.value.status_code == 400
    assert "prepaid" in exc_info.value.detail.lower()


def test_COD_2_pincode_level_cod_disable_blocks_cod(db_session):
    _seed_pincode(db_session, pincode="628502", cod_enabled=False)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    with pytest.raises(HTTPException) as exc_info:
        _place(
            db_session, cart, customer,
            address=dict(line1="X", city="Y", state="Tamil Nadu", pincode="628502"),
        )
    assert exc_info.value.status_code == 400
    assert "prepaid" in exc_info.value.detail.lower()


def test_COD_pincode_specific_cap_blocks_below_the_store_wide_cap(db_session):
    """A pentest pass found this only ever enforced the store-wide
    `cod_max_order_value` — a pincode's own, tighter
    `cod_max_order_value_override` was silently never checked, so a
    ₹1,050 COD order sailed through on a pincode configured with a ₹100
    local cap."""
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_max_order_value=5000))
    settings_service.create_pincode(
        db_session, ServiceablePincodeIn(pincode="628503", area_name="Remote taluk", cod_max_order_value_override=100)
    )
    product = _seed_product(db_session, price=1050, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    with pytest.raises(HTTPException) as exc_info:
        _place(db_session, cart, customer, address=dict(line1="X", city="Y", state="Tamil Nadu", pincode="628503"))
    assert exc_info.value.status_code == 400
    assert "prepaid" in exc_info.value.detail.lower()


def test_COD_pincode_specific_cap_overrides_a_stricter_store_wide_cap(db_session):
    """The pincode's own override wins in both directions — it isn't
    just an additional, tighter restriction on top of the store-wide
    cap: a looser pincode override correctly allows an order the
    store-wide cap alone would have blocked."""
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_max_order_value=100))
    settings_service.create_pincode(
        db_session, ServiceablePincodeIn(pincode="628504", area_name="Trusted taluk", cod_max_order_value_override=5000)
    )
    product = _seed_product(db_session, price=1050, stock=5, slug="looser-override")
    customer = _make_customer(db_session, phone="+919555500002")
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer, address=dict(line1="X", city="Y", state="Tamil Nadu", pincode="628504"))
    assert order.status == OrderStatus.CONFIRMED


def test_ORD_1_illegal_transition_returns_409(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)  # now CONFIRMED

    with pytest.raises(HTTPException) as exc_info:
        order_service.transition_order_status(db_session, order, OrderStatus.SHIPPED)  # skips PACKED
    assert exc_info.value.status_code == 409


def test_ORD_1_valid_transition_sequence_succeeds(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    order_service.transition_order_status(db_session, order, OrderStatus.SHIPPED)
    db_session.commit()
    assert order.status == OrderStatus.SHIPPED


def test_ORD_4_every_change_is_logged(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED, staff_id="staff-123")
    db_session.commit()

    statuses = [(log.status, log.changed_by_staff_id) for log in order.status_logs]
    assert (OrderStatus.PLACED, None) in statuses
    assert (OrderStatus.CONFIRMED, None) in statuses
    assert (OrderStatus.PACKED, "staff-123") in statuses


def test_self_service_cancel_allowed_before_cutoff(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)  # CONFIRMED, before default cutoff "packed"

    cancelled = order_service.self_service_cancel(db_session, order, customer_id=customer.id)
    assert cancelled.status == OrderStatus.CANCELLED


def test_self_service_cancel_blocked_after_cutoff(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    order = _place(db_session, cart, customer)
    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        order_service.self_service_cancel(db_session, order, customer_id=customer.id)
    assert exc_info.value.status_code == 409


def test_self_service_cancel_restocks_inventory(db_session):
    """A pentest pass found cancelling an order never returned its stock —
    place+cancel cost a shopper nothing (COD, no payment captured) while
    permanently erasing real inventory. `transition_order_status` must
    now restock every line when an order moves to CANCELLED."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=2)
    order = _place(db_session, cart, customer)  # CONFIRMED, stock now 3

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 3

    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    db_session.refresh(variant)
    assert variant.stock_qty == 5  # fully restored


def test_repeated_place_and_cancel_never_loses_stock(db_session):
    """The exact exploit chain: place an order, cancel it, repeat. Stock
    must return to its starting point every time, not drain to zero."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    variant = product.variants[0]

    for _ in range(3):
        cart = _cart_with_item(db_session, customer, variant, qty=5)
        order = _place(db_session, cart, customer)
        db_session.refresh(variant)
        assert variant.stock_qty == 0

        order_service.self_service_cancel(db_session, order, customer_id=customer.id)
        db_session.refresh(variant)
        assert variant.stock_qty == 5


def test_admin_cancel_via_transition_order_status_restocks_too(db_session):
    """The same restock must happen regardless of which caller drives the
    transition — an admin status update, not just self-service cancel."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=3)
    order = _place(db_session, cart, customer)  # CONFIRMED, stock now 2

    order_service.transition_order_status(db_session, order, OrderStatus.CANCELLED, staff_id="staff-123")
    db_session.commit()

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5


def test_cart_cleared_after_cod_confirmation_but_not_before(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    _place(db_session, cart, customer)

    db_session.refresh(cart)
    assert cart.items == []


# --- W1 pentest fix: a withdrawn product must not be checkable out ---------


def test_place_order_rejects_a_withdrawn_product_already_in_cart(db_session):
    """A pentest pass found a cart line added before its product was
    withdrawn (Product.is_active False) could still be checked out — only
    `variant.is_active` was ever checked in `_deduct_stock_or_raise`."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5, slug="saree-withdrawn-order")
    customer = _make_customer(db_session, phone="+919555500099")
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    product.is_active = False
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        _place(db_session, cart, customer)
    assert exc_info.value.status_code == 400

    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5  # untouched — the order never went through


# --- F57: wallet redemption at checkout -------------------------------------


def _give_wallet_balance(db_session, customer, amount) -> None:
    customer.wallet_balance = amount
    db_session.commit()


def test_wallet_partial_redemption_reduces_payable_and_debits_ledger(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-1")
    customer = _make_customer(db_session, phone="+919555500101")
    _give_wallet_balance(db_session, customer, 300)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer, wallet_amount=300)

    assert float(order.wallet_amount_used) == 300
    assert order.status == OrderStatus.CONFIRMED  # plain COD, unaffected by partial wallet
    db_session.refresh(customer)
    assert float(customer.wallet_balance) == 0

    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert float(payment.amount) == float(order.total) - 300

    ledger = db_session.query(WalletLedger).filter_by(order_id=order.id).one()
    assert ledger.type == WalletTransactionType.DEBIT
    assert float(ledger.amount) == 300
    assert ledger.created_by_staff_id is None  # self-service, no staff involved
    assert "checkout" in ledger.reason.lower()


def test_wallet_not_requested_leaves_balance_and_ledger_untouched(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5, slug="saree-wallet-2")
    customer = _make_customer(db_session, phone="+919555500102")
    _give_wallet_balance(db_session, customer, 500)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer)  # wallet_amount omitted -> defaults to 0

    assert float(order.wallet_amount_used) == 0
    db_session.refresh(customer)
    assert float(customer.wallet_balance) == 500
    assert db_session.query(WalletLedger).filter_by(order_id=order.id).count() == 0


def test_wallet_amount_clamped_to_order_total_not_overcharged(db_session):
    """A shopper with more wallet balance than the order costs can't have
    more than the order total debited — the excess stays in their wallet."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-3")
    customer = _make_customer(db_session, phone="+919555500103")
    _give_wallet_balance(db_session, customer, 5000)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer, wallet_amount=5000)

    assert float(order.wallet_amount_used) == float(order.total)
    db_session.refresh(customer)
    assert float(customer.wallet_balance) == 5000 - float(order.total)


def test_wallet_insufficient_balance_rolls_back_the_whole_order(db_session):
    """The client's requested wallet_amount is only clamped to the order
    total here, not the real balance — post_wallet_entry's own
    row-locked check is what's authoritative (mirrors how a coupon that
    went stale between quote and placement fails the whole order above,
    rather than silently applying a different amount). A mismatch must
    roll back everything, not silently apply less wallet than asked."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-4")
    customer = _make_customer(db_session, phone="+919555500104")
    _give_wallet_balance(db_session, customer, 10)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    with pytest.raises(HTTPException) as exc_info:
        _place(db_session, cart, customer, wallet_amount=500)
    assert exc_info.value.status_code == 400
    # place_order never calls db.commit() on this path, but within the
    # same still-open session/transaction its own flush()es (the Order
    # row, the stock deduction) stay visible to a same-session query
    # regardless — exactly like production, where get_db()'s finally:
    # db.close() is what actually discards them via an implicit
    # rollback. Do that explicitly here to observe the same outcome a
    # real request would.
    db_session.rollback()

    assert db_session.query(Order).count() == 0
    variant = db_session.get(ProductVariant, product.variants[0].id)
    assert variant.stock_qty == 5  # stock deduction rolled back too
    db_session.refresh(customer)
    assert float(customer.wallet_balance) == 10  # untouched


def test_wallet_full_coverage_skips_payment_for_prepaid_order(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-5")
    customer = _make_customer(db_session, phone="+919555500105")
    _give_wallet_balance(db_session, customer, 2000)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer, delivery_method="prepaid", wallet_amount=2000)

    assert float(order.wallet_amount_used) == float(order.total)
    assert order.status == OrderStatus.CONFIRMED  # no gateway step needed
    db_session.refresh(cart)
    assert cart.items == []  # cleared immediately, same as plain COD

    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert payment.payment_type == PaymentType.PREPAID_FULL
    assert payment.status == PaymentStatus.PAID
    assert float(payment.amount) == 0


def test_wallet_full_coverage_skips_remittance_for_cod_order(db_session):
    """Nothing left to collect on delivery means no CODRemittance row —
    the reconciliation queue shouldn't have to special-case a Rs 0 COD
    collection."""
    _seed_pincode(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-6")
    customer = _make_customer(db_session, phone="+919555500106")
    _give_wallet_balance(db_session, customer, 2000)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer, delivery_method="cod", wallet_amount=2000)

    assert order.status == OrderStatus.CONFIRMED
    assert db_session.query(CODRemittance).filter_by(order_id=order.id).count() == 0


def test_wallet_combines_with_a_coupon(db_session):
    _seed_pincode(db_session)
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-7")
    customer = _make_customer(db_session, phone="+919555500107")
    _give_wallet_balance(db_session, customer, 200)
    coupon = Coupon(code="WALLET10", discount_type=DiscountType.PERCENT, value=10)
    db_session.add(coupon)
    db_session.commit()
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)
    cart.coupon_code = "WALLET10"
    db_session.commit()

    order = _place(db_session, cart, customer, wallet_amount=200)

    assert float(order.discount) == 100  # 10% of 1000, the coupon's own share
    assert float(order.wallet_amount_used) == 200  # wallet still applied on top
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert float(payment.amount) == float(order.total) - 200


def test_wallet_reduces_cod_token_advance_when_it_partially_covers_the_order(db_session):
    _seed_pincode(db_session)
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(cod_token_advance_enabled=True))
    product = _seed_product(db_session, price=1000, stock=5, slug="saree-wallet-8")
    customer = _make_customer(db_session, phone="+919555500108")
    # Order total is ~1050 (5% tax); leave less than the Rs 50 default
    # advance still payable so the advance itself must shrink to match.
    _give_wallet_balance(db_session, customer, 1020)
    cart = _cart_with_item(db_session, customer, product.variants[0], qty=1)

    order = _place(db_session, cart, customer, wallet_amount=1020)

    payable = float(order.total) - 1020
    assert 0 < payable < 50
    payment = db_session.query(Payment).filter_by(order_id=order.id).one()
    assert payment.payment_type == PaymentType.COD_TOKEN_ADVANCE
    assert float(payment.amount) == payable  # capped below the usual Rs 50 advance
    assert order.status == OrderStatus.PLACED  # still awaiting that (small) advance


def test_an_address_typed_at_checkout_is_saved_as_home_and_first_becomes_default(db_session):
    """F83 — it used to be saved with the label "Checkout", which then showed
    in the customer's address book as though it were a place."""
    from app.modules.customers.models import Address

    _seed_pincode(db_session)
    product = _seed_product(db_session, stock=5)
    customer = _make_customer(db_session, phone="+919555500077")

    _place(db_session, _cart_with_item(db_session, customer, product.variants[0]), customer)
    _place(
        db_session, _cart_with_item(db_session, customer, product.variants[0]), customer,
        address=dict(line1="7 Second St", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
    )

    saved = db_session.query(Address).filter_by(customer_id=customer.id).order_by(Address.line1).all()
    assert [a.label for a in saved] == ["Home", "Home"]
    assert [a.line1 for a in saved if a.is_default] == ["12 Main St"]
