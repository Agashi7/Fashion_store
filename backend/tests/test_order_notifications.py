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
