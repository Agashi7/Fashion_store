"""Order status changes also queue an email when the customer has one on
file — Module 4.6: "Backs up WhatsApp/SMS for shoppers who want a
written record."""
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn


def _make_customer(db_session, phone="+919444400001", email=None) -> Customer:
    customer = Customer(phone=phone, name="Priya", email=email, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_and_place_cod_order(db_session, customer, pincode="628601", slug="email-item"):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=500, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def test_no_email_queued_when_customer_has_none(db_session, fake_email):
    customer = _make_customer(db_session, email=None)
    _seed_and_place_cod_order(db_session, customer)
    assert fake_email.sent == []


def test_order_confirmed_email_has_invoice_attached(db_session, fake_email):
    customer = _make_customer(db_session, phone="+919444400002", email="priya@example.com")
    order = _seed_and_place_cod_order(db_session, customer, pincode="628602", slug="email-item2")

    assert len(fake_email.sent) == 1
    sent = fake_email.sent[0]
    assert sent["to_email"] == "priya@example.com"
    assert sent["subject"] == f"Order Confirmed — #{order.id}"
    assert "Priya" in sent["html_body"]
    assert len(sent["attachments"]) == 1
    filename, content, subtype = sent["attachments"][0]
    assert filename == f"invoice-{order.id}.pdf"
    assert subtype == "pdf"
    assert content[:4] == b"%PDF"


def test_order_shipped_email_has_no_attachment(db_session, fake_email):
    customer = _make_customer(db_session, phone="+919444400003", email="shipped@example.com")
    order = _seed_and_place_cod_order(db_session, customer, pincode="628603", slug="email-item3")
    fake_email.sent.clear()

    from app.core.security import hash_password
    from app.modules.staff.models import Staff, StaffRole

    staff = Staff(name="Packer", phone="+919444499001", password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()
    order_service.transition_order_status(db_session, order, OrderStatus.SHIPPED, staff_id=staff.id)
    db_session.commit()
    from app.modules.orders.notifications import notify_order_status

    notify_order_status(db_session, order)

    assert len(fake_email.sent) == 1
    assert fake_email.sent[0]["subject"] == f"Your order has shipped — #{order.id}"
    assert fake_email.sent[0]["attachments"] == []


def test_self_service_cancellation_queues_cancelled_email(db_session, fake_email):
    customer = _make_customer(db_session, phone="+919444400004", email="cancel@example.com")
    order = _seed_and_place_cod_order(db_session, customer, pincode="628604", slug="email-item4")
    fake_email.sent.clear()

    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    assert len(fake_email.sent) == 1
    assert fake_email.sent[0]["subject"] == f"Order Cancelled — #{order.id}"


def test_intermediate_transition_sends_no_email(db_session, fake_email):
    customer = _make_customer(db_session, phone="+919444400005", email="packed@example.com")
    order = _seed_and_place_cod_order(db_session, customer, pincode="628605", slug="email-item5")
    fake_email.sent.clear()
    from app.modules.orders.notifications import notify_order_status

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()
    notify_order_status(db_session, order)

    assert fake_email.sent == []


def test_refund_processed_email_fires_on_store_credit_resolution(db_session, fake_email):
    """A COD return resolves to store credit (WP13) — the refund_processed
    email should fire the same as the WhatsApp send does."""
    from app.core.security import hash_password
    from app.modules.orders.models import OrderStatus as OS
    from app.modules.returns import service as returns_service
    from app.modules.returns.models import ReturnReason
    from app.modules.staff.models import Staff, StaffRole

    customer = _make_customer(db_session, phone="+919444400006", email="refund@example.com")
    order = _seed_and_place_cod_order(db_session, customer, pincode="628606", slug="email-item6")
    for target in (OS.PACKED, OS.SHIPPED, OS.OUT_FOR_DELIVERY, OS.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    fake_email.sent.clear()

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.SIZE_FIT, photo_url=None,
    )
    staff = Staff(name="Owner", phone="+919444499002", password_hash=hash_password("x"), role=StaffRole.OWNER)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)

    updated, refund_amount = returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff.id,
    )
    db_session.commit()
    returns_service.notify_refund_processed(db_session, order, refund_amount)

    assert len(fake_email.sent) == 1
    assert fake_email.sent[0]["subject"] == f"Refund Processed — #{order.id}"
