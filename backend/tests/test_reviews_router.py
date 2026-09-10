"""HTTP-level smoke test for WP15's review submission, moderation, and
public product-reviews endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _customer_with_token(db_session, phone="+919222400001"):
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def _staff_token(db_session, phone="+919222400099") -> str:
    staff = Staff(name="Moderator", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def _place_and_deliver(db_session, customer, pincode="631101"):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{pincode}", slug=f"cat-{pincode}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=f"item-{pincode}", category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Blue", sku=f"SKU-{pincode}", price=500, stock_qty=5)],
        ),
    )
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    return product, order


def test_submit_review_and_admin_moderation_flow_via_http(client, db_session):
    customer, token = _customer_with_token(db_session)
    product, order = _place_and_deliver(db_session, customer)

    resp = client.post(
        "/api/v1/reviews",
        data={"order_item_id": order.items[0].id, "rating": 5, "review_text": "Fits perfectly", "fit_feedback": "true_to_size"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    review_id = resp.json()["id"]
    assert resp.json()["status"] == "pending"
    assert resp.json()["customer_name"] == "Verified Buyer"

    resp = client.get(f"/api/v1/products/{product.slug}/reviews")
    assert resp.status_code == 200, resp.text
    assert resp.json()["review_count"] == 0  # still pending

    staff_token = _staff_token(db_session)
    staff_headers = {"Authorization": f"Bearer {staff_token}"}

    resp = client.get("/api/v1/reviews/admin", params={"status": "pending"}, headers=staff_headers)
    assert resp.status_code == 200, resp.text
    assert review_id in {r["id"] for r in resp.json()}

    resp = client.patch(f"/api/v1/reviews/admin/{review_id}/moderate", json={"approve": True}, headers=staff_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"

    resp = client.get(f"/api/v1/products/{product.slug}/reviews")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["review_count"] == 1
    assert body["fit_feedback"]["true_to_size_percent"] == 100.0


def test_submit_review_requires_customer_auth(client, db_session):
    resp = client.post(
        "/api/v1/reviews", data={"order_item_id": "x", "rating": 5, "review_text": "y"}
    )
    assert resp.status_code == 401


def test_invalid_rating_returns_422(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919222400002")
    product, order = _place_and_deliver(db_session, customer, pincode="631102")

    resp = client.post(
        "/api/v1/reviews",
        data={"order_item_id": order.items[0].id, "rating": 9, "review_text": "Too high"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_reviews_admin_endpoints_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/reviews/admin")
    assert resp.status_code == 401


def test_public_product_reviews_for_new_product_is_empty(client, db_session):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Empty Cat", slug="empty-cat"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="No Reviews Yet", slug="no-reviews-yet", category_id=category.id, base_price=200,
            variants=[VariantIn(size="M", color="Black", sku="SKU-NOREV", price=200, stock_qty=5)],
        ),
    )
    resp = client.get(f"/api/v1/products/{product.slug}/reviews")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"average_rating": None, "review_count": 0, "fit_feedback": None, "reviews": []}
