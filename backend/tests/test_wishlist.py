"""Wishlist — Master Plan WP16: model + endpoints (Module 1.8), restock/
discount alerts.
"""
import pytest
from fastapi import HTTPException

from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.products import service as product_service
from app.modules.products import stock as stock_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn, VariantUpdateIn
from app.modules.wishlist import service as wishlist_service
from app.modules.wishlist.models import Wishlist
from app.modules.wishlist.schemas import WishlistAddIn


def _make_customer(db_session, phone="+919333300001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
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


def test_add_to_wishlist_creates_entry(db_session):
    customer = _make_customer(db_session)
    _, variant = _seed_variant(db_session, slug="wl1")

    item = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id,
        payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True),
    )
    assert item.customer_id == customer.id
    assert item.variant_id == variant.id
    assert item.notify_on_restock is True
    assert item.notify_on_discount is False


def test_add_to_wishlist_is_idempotent_upserts_flags(db_session):
    customer = _make_customer(db_session, phone="+919333300002")
    _, variant = _seed_variant(db_session, slug="wl2")

    first = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=False)
    )
    second = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )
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
    item = wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id)
    )
    wishlist_service.remove_from_wishlist(db_session, customer_id=customer.id, wishlist_id=item.id)
    assert db_session.get(Wishlist, item.id) is None


def test_remove_someone_elses_item_404s(db_session):
    owner = _make_customer(db_session, phone="+919333300005")
    other = _make_customer(db_session, phone="+919333300006")
    _, variant = _seed_variant(db_session, slug="wl4")
    item = wishlist_service.add_to_wishlist(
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
    item = wishlist_service.add_to_wishlist(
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
    item = wishlist_service.add_to_wishlist(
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

    stock_service.adjust_stock(db_session, variant.id, delta=5)

    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "wishlist_back_in_stock"
    assert fake_whatsapp.sent[0]["to_phone"] == customer.phone


def test_restock_alert_not_fired_when_flag_off(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300012")
    _, variant = _seed_variant(db_session, slug="wl9", stock=0)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=False)
    )

    stock_service.adjust_stock(db_session, variant.id, delta=5)

    assert fake_whatsapp.sent == []


def test_restock_alert_not_fired_without_crossing_zero(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300013")
    _, variant = _seed_variant(db_session, slug="wl10", stock=5)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_restock=True)
    )

    stock_service.adjust_stock(db_session, variant.id, delta=5)  # 5 -> 10, never touched zero

    assert fake_whatsapp.sent == []


def test_discount_alert_fires_on_price_drop(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300014")
    _, variant = _seed_variant(db_session, slug="wl11", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=True)
    )

    product_service.update_variant(db_session, variant.id, VariantUpdateIn(price=800))

    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["template_name"] == "wishlist_price_drop"


def test_discount_alert_not_fired_on_price_increase(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300015")
    _, variant = _seed_variant(db_session, slug="wl12", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=True)
    )

    product_service.update_variant(db_session, variant.id, VariantUpdateIn(price=1200))

    assert fake_whatsapp.sent == []


def test_discount_alert_not_fired_when_flag_off(db_session, fake_whatsapp):
    customer = _make_customer(db_session, phone="+919333300016")
    _, variant = _seed_variant(db_session, slug="wl13", price=1000)
    wishlist_service.add_to_wishlist(
        db_session, customer_id=customer.id, payload=WishlistAddIn(variant_id=variant.id, notify_on_discount=False)
    )

    product_service.update_variant(db_session, variant.id, VariantUpdateIn(price=500))

    assert fake_whatsapp.sent == []
