"""Reviews — Master Plan WP15: verified-purchase submit (Module 6.1),
moderation queue (6.2), size-fit aggregation (6.3).
"""
import pytest
from fastapi import HTTPException

from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.reviews import service as review_service
from app.modules.reviews.models import FitFeedback, ReviewStatus
from app.modules.reviews.schemas import ReviewCreateIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn, StoreSettingsUpdateIn


def _make_customer(db_session, phone="+919222300001", name=None) -> Customer:
    customer = Customer(phone=phone, name=name, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_variant(db_session, price=1000, slug="rev"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=5)],
        ),
    )
    return product, product.variants[0]


def _place_and_deliver(db_session, customer, variant, pincode="631001") -> Order:
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)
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
    return order


def test_cannot_review_before_delivered(db_session):
    customer = _make_customer(db_session)
    _, variant = _seed_variant(db_session, slug="rev1")
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="631002"))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=1)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="631002"),
        ),
    )
    assert order.status == OrderStatus.CONFIRMED

    with pytest.raises(HTTPException) as exc_info:
        review_service.submit_review(
            db_session, customer_id=customer.id,
            payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Great!"),
        )
    assert exc_info.value.status_code == 400


def test_submit_review_pending_by_default(db_session):
    customer = _make_customer(db_session, phone="+919222300002")
    _, variant = _seed_variant(db_session, slug="rev2")
    order = _place_and_deliver(db_session, customer, variant, pincode="631003")

    review = review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(
            order_item_id=order.items[0].id, rating=4, review_text="Good fabric",
            fit_feedback=FitFeedback.TRUE_TO_SIZE,
        ),
    )
    assert review.status == ReviewStatus.PENDING


def test_submit_review_auto_publish_enabled(db_session):
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(reviews_auto_publish=True))
    customer = _make_customer(db_session, phone="+919222300003")
    _, variant = _seed_variant(db_session, slug="rev3")
    order = _place_and_deliver(db_session, customer, variant, pincode="631004")

    review = review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Loved it"),
    )
    assert review.status == ReviewStatus.APPROVED


def test_duplicate_review_for_same_order_item_conflicts(db_session):
    customer = _make_customer(db_session, phone="+919222300004")
    _, variant = _seed_variant(db_session, slug="rev4")
    order = _place_and_deliver(db_session, customer, variant, pincode="631005")

    review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=3, review_text="Ok"),
    )
    with pytest.raises(HTTPException) as exc_info:
        review_service.submit_review(
            db_session, customer_id=customer.id,
            payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=1, review_text="Changed my mind"),
        )
    assert exc_info.value.status_code == 409


def test_review_for_someone_elses_order_404s(db_session):
    owner = _make_customer(db_session, phone="+919222300005")
    other = _make_customer(db_session, phone="+919222300006")
    _, variant = _seed_variant(db_session, slug="rev5")
    order = _place_and_deliver(db_session, owner, variant, pincode="631006")

    with pytest.raises(HTTPException) as exc_info:
        review_service.submit_review(
            db_session, customer_id=other.id,
            payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Not mine"),
        )
    assert exc_info.value.status_code == 404


def test_moderate_approve_makes_review_visible(db_session):
    customer = _make_customer(db_session, phone="+919222300007")
    product, variant = _seed_variant(db_session, slug="rev6")
    order = _place_and_deliver(db_session, customer, variant, pincode="631007")
    review = review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Excellent"),
    )
    assert review.status == ReviewStatus.PENDING

    out = review_service.get_product_reviews(db_session, product.id)
    assert out.review_count == 0  # pending, not shown yet

    review_service.moderate_review(db_session, review.id, approve=True)
    db_session.commit()

    out = review_service.get_product_reviews(db_session, product.id)
    assert out.review_count == 1
    assert out.reviews[0].rating == 5


def test_moderate_reject_stays_hidden(db_session):
    customer = _make_customer(db_session, phone="+919222300008")
    product, variant = _seed_variant(db_session, slug="rev7")
    order = _place_and_deliver(db_session, customer, variant, pincode="631008")
    review = review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=1, review_text="Spam-ish"),
    )
    review_service.moderate_review(db_session, review.id, approve=False)
    db_session.commit()

    out = review_service.get_product_reviews(db_session, product.id)
    assert out.review_count == 0


def test_moderation_is_reversible_and_updates_public_visibility(db_session):
    """F39: moderation used to 409 on anything not still PENDING, which
    made the admin UI's Unpublish/Publish impossible and left a review
    approved by mistake (or auto-approved by `reviews_auto_publish`)
    publicly visible with no way to take it down."""
    customer = _make_customer(db_session, phone="+919222300009")
    product, variant = _seed_variant(db_session, slug="rev8")
    order = _place_and_deliver(db_session, customer, variant, pincode="631009")
    review = review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=4, review_text="Nice"),
    )
    review_service.moderate_review(db_session, review.id, approve=True)
    db_session.commit()
    assert review_service.get_product_reviews(db_session, product.id).review_count == 1

    # Unpublish — the case that was impossible before.
    review_service.moderate_review(db_session, review.id, approve=False)
    db_session.commit()
    assert review.status == ReviewStatus.REJECTED
    # The cached aggregate has to drop it too, not just the DB row —
    # bumping the cache only on approve would leave it live on the PDP.
    assert review_service.get_product_reviews(db_session, product.id).review_count == 0

    # And back again.
    review_service.moderate_review(db_session, review.id, approve=True)
    db_session.commit()
    assert review.status == ReviewStatus.APPROVED
    assert review_service.get_product_reviews(db_session, product.id).review_count == 1


def test_moderating_a_missing_review_still_404s(db_session):
    with pytest.raises(HTTPException) as exc_info:
        review_service.moderate_review(db_session, "no-such-review-id", approve=True)
    assert exc_info.value.status_code == 404


def test_fit_feedback_aggregate_percentages(db_session):
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(reviews_auto_publish=True))
    product, variant = _seed_variant(db_session, slug="rev9")

    feedbacks = [FitFeedback.RUNS_SMALL, FitFeedback.TRUE_TO_SIZE, FitFeedback.TRUE_TO_SIZE, FitFeedback.RUNS_LARGE]
    for i, fb in enumerate(feedbacks):
        customer = _make_customer(db_session, phone=f"+91922230001{i}")
        order = _place_and_deliver(db_session, customer, variant, pincode=f"63101{i}")
        review_service.submit_review(
            db_session, customer_id=customer.id,
            payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=4, review_text="x", fit_feedback=fb),
        )

    out = review_service.get_product_reviews(db_session, product.id)
    assert out.review_count == 4
    assert out.fit_feedback.total_responses == 4
    assert out.fit_feedback.runs_small_percent == 25.0
    assert out.fit_feedback.true_to_size_percent == 50.0
    assert out.fit_feedback.runs_large_percent == 25.0


def test_customer_with_no_name_shows_verified_buyer(db_session):
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(reviews_auto_publish=True))
    customer = _make_customer(db_session, phone="+919222399001", name=None)
    product, variant = _seed_variant(db_session, slug="rev10")
    order = _place_and_deliver(db_session, customer, variant, pincode="631020")
    review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Nice"),
    )

    out = review_service.get_product_reviews(db_session, product.id)
    assert out.reviews[0].customer_name == "Verified Buyer"


# --- RV3/RV4/RV5/RV7 pentest fixes ------------------------------------------

def test_customer_display_name_shows_first_name_and_last_initial(db_session):
    """A pentest pass found this returned a customer's full name
    verbatim to every public visitor — a DPDP-flavoured over-share.
    First name + last initial keeps it recognisable without exposing
    the full surname."""
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(reviews_auto_publish=True))
    customer = _make_customer(db_session, phone="+919222399002", name="Priya Ramasamy")
    product, variant = _seed_variant(db_session, slug="rev11")
    order = _place_and_deliver(db_session, customer, variant, pincode="631021")
    review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Lovely"),
    )

    out = review_service.get_product_reviews(db_session, product.id)
    assert out.reviews[0].customer_name == "Priya R."


def test_review_out_does_not_expose_customer_id(db_session):
    """A pentest pass found ReviewOut leaked the reviewer's internal
    account ID on a fully public endpoint."""
    settings_service.update_settings(db_session, StoreSettingsUpdateIn(reviews_auto_publish=True))
    customer = _make_customer(db_session, phone="+919222399003", name="Test Buyer")
    product, variant = _seed_variant(db_session, slug="rev12")
    order = _place_and_deliver(db_session, customer, variant, pincode="631022")
    review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=order.items[0].id, rating=5, review_text="Good"),
    )

    out = review_service.get_product_reviews(db_session, product.id)
    assert not hasattr(out.reviews[0], "customer_id")
    assert "customer_id" not in out.reviews[0].model_dump()


def test_cannot_review_an_item_returned_for_a_refund(db_session):
    """A pentest pass found a shopper could submit a "verified buyer"
    review for an item they'd already returned and been refunded for."""
    from app.modules.returns import service as returns_service
    from app.modules.returns.models import ReturnReason
    from app.modules.staff.models import Staff, StaffRole

    customer = _make_customer(db_session, phone="+919222399004")
    product, variant = _seed_variant(db_session, slug="rev13")
    order = _place_and_deliver(db_session, customer, variant, pincode="631023")
    item = order.items[0]

    staff = Staff(name="Returns Clerk", phone="+919222399099", password_hash="x", role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.DAMAGED, photo_url=None,
    )
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff.id,
    )
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        review_service.submit_review(
            db_session, customer_id=customer.id,
            payload=ReviewCreateIn(order_item_id=item.id, rating=5, review_text="Still great!"),
        )
    assert exc_info.value.status_code == 400


def test_a_pending_return_does_not_block_reviewing(db_session):
    """Only a completed (REFUNDED) return blocks a review — a shopper
    can still honestly review an item while a return/exchange request
    is merely pending."""
    from app.modules.returns import service as returns_service
    from app.modules.returns.models import ReturnReason

    customer = _make_customer(db_session, phone="+919222399005")
    product, variant = _seed_variant(db_session, slug="rev14")
    order = _place_and_deliver(db_session, customer, variant, pincode="631024")
    item = order.items[0]

    returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.SIZE_FIT, photo_url=None,
    )

    review = review_service.submit_review(
        db_session, customer_id=customer.id,
        payload=ReviewCreateIn(order_item_id=item.id, rating=3, review_text="Decent, requesting an exchange"),
    )
    assert review.id is not None


def test_whitespace_only_review_text_rejected():
    with pytest.raises(ValueError):
        ReviewCreateIn(order_item_id="x", rating=5, review_text="    ")


def test_review_text_over_max_length_rejected():
    with pytest.raises(ValueError):
        ReviewCreateIn(order_item_id="x", rating=5, review_text="a" * 5001)


def test_review_text_is_stripped():
    payload = ReviewCreateIn(order_item_id="x", rating=5, review_text="  Great fit!  ")
    assert payload.review_text == "Great fit!"


def test_concurrent_duplicate_review_submission_does_not_500(db_session, monkeypatch):
    """A pentest pass found submitting the same review twice at once
    raised a raw IntegrityError -> 500 instead of the intended 409 —
    the same unguarded race class as the returns module's RT1."""
    from app.modules.reviews import service as review_service_module
    from app.modules.reviews.models import Review

    customer = _make_customer(db_session, phone="+919222399006")
    product, variant = _seed_variant(db_session, slug="rev15")
    order = _place_and_deliver(db_session, customer, variant, pincode="631025")
    item = order.items[0]
    payload = ReviewCreateIn(order_item_id=item.id, rating=4, review_text="Racing review")

    real_validate = review_service_module.validate_review_eligibility
    calls = {"n": 0}

    def racing_validate(db, *, customer_id, payload):
        calls["n"] += 1
        result = real_validate(db, customer_id=customer_id, payload=payload)
        if calls["n"] == 1:
            db.add(
                Review(
                    order_item_id=payload.order_item_id, customer_id=customer_id, product_id=variant.product_id,
                    rating=5, review_text="Winning concurrent review", status=ReviewStatus.PENDING,
                )
            )
            db.flush()
        return result

    monkeypatch.setattr(review_service_module, "validate_review_eligibility", racing_validate)

    with pytest.raises(HTTPException) as exc_info:
        review_service.submit_review(db_session, customer_id=customer.id, payload=payload)
    assert exc_info.value.status_code == 409

    assert db_session.query(Review).filter_by(order_item_id=item.id).count() == 1
