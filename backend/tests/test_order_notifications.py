"""Order status changes queue the right WhatsApp template — Module 4.5:
"Fires at every major status change"."""
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn


def _make_customer(db_session, phone="+919333300001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_and_place_cod_order(db_session, customer):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501"))
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat", slug="cat"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug="item", category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Red", sku="SKU-1", price=500, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628501"),
        ),
    )


def test_immediate_cod_confirmation_queues_order_confirmed(db_session, fake_whatsapp):
    customer = _make_customer(db_session)
    order = _seed_and_place_cod_order(db_session, customer)

    assert order.status == OrderStatus.CONFIRMED
    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "order_confirmed"
    assert fake_whatsapp.sent[0]["to_phone"] == customer.phone
    assert fake_whatsapp.sent[0]["params"]["order_id"] == order.id


def test_self_service_cancellation_queues_order_cancelled(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300002")
    order = _seed_and_place_cod_order(db_session, customer)
    fake_whatsapp.sent.clear()  # discard the order_confirmed send from placement

    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "order_cancelled"


def test_intermediate_transitions_send_no_notification(db_session, fake_whatsapp):
    """PACKED has no template in the spec's WhatsApp flow list — confirms
    the status->template mapping itself is a deliberate no-op for it,
    not just that no call site happens to invoke notify_order_status yet."""
    from app.modules.orders.notifications import notify_order_status

    customer = _make_customer(db_session, phone="+919333300003")
    order = _seed_and_place_cod_order(db_session, customer)
    fake_whatsapp.sent.clear()

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()
    notify_order_status(db_session, order)

    assert fake_whatsapp.sent == []


# --- N3 pentest fix: a broker failure must never propagate back to a -------
# --- caller whose own state change is already committed --------------------


def test_broker_failure_queuing_whatsapp_does_not_raise_and_email_still_queues(db_session, fake_email, monkeypatch):
    """A pentest pass found `.delay()` — a synchronous call to the
    broker — was never guarded: a broker failure (Redis down, a network
    blip) raised straight out of notify_order_status, into a caller
    whose order status change was *already committed*. Reproduced live:
    the caller had no way to tell that apart from the state change
    itself failing, surfaced as a 500, and a retry of the same request
    hit the order's own state machine on an already-transitioned order
    and got a 409 — with the email backup never even queued, since the
    WhatsApp queue attempt (which failed) always ran first."""
    from app.modules.orders.notifications import notify_order_status
    from app.tasks.notification_tasks import send_whatsapp_template

    customer = _make_customer(db_session, phone="+919333300004")
    customer.email = "backup@example.com"
    db_session.commit()
    order = _seed_and_place_cod_order(db_session, customer)
    fake_email.sent.clear()

    def _broker_down(**kwargs):
        raise ConnectionError("simulated broker failure")

    monkeypatch.setattr(send_whatsapp_template, "delay", _broker_down)

    # Must not raise, even though queuing WhatsApp just failed — the
    # order's own status change (already committed by place_order
    # above) must never be put at risk by a notification-layer failure.
    notify_order_status(db_session, order)

    # The email backup must still have been attempted independently —
    # not skipped just because the WhatsApp queue attempt (which always
    # runs first) failed.
    assert len(fake_email.sent) == 1
    assert fake_email.sent[0]["to_email"] == "backup@example.com"


def test_broker_failure_queuing_email_does_not_raise(db_session, fake_whatsapp, monkeypatch):
    from app.modules.orders.notifications import notify_order_status
    from app.tasks.notification_tasks import send_email_template

    customer = _make_customer(db_session, phone="+919333300005")
    customer.email = "backup2@example.com"
    db_session.commit()
    order = _seed_and_place_cod_order(db_session, customer)
    fake_whatsapp.sent.clear()

    def _broker_down(**kwargs):
        raise ConnectionError("simulated broker failure")

    monkeypatch.setattr(send_email_template, "delay", _broker_down)

    notify_order_status(db_session, order)  # must not raise

    # WhatsApp, queued first, still succeeded independently of the
    # email queue attempt's own failure right after it.
    assert len(fake_whatsapp.sent) == 1
