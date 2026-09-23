"""Reviews & Trust — Reconciled Spec Module 6.1/6.2/6.3.

Ref: Master Plan WP15.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.cache import (
    LISTING_CACHE_TTL_SECONDS,
    bump_products_cache_version,
    cache_get_json,
    cache_set_json,
    get_products_cache_version,
)
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderItem, OrderStatus
from app.modules.products.models import ProductVariant
from app.modules.returns.models import Return, ReturnStatus
from app.modules.reviews.models import FitFeedback, Review, ReviewStatus
from app.modules.reviews.schemas import FitFeedbackAggregateOut, ProductReviewsOut, ReviewCreateIn, ReviewOut
from app.modules.settings.service import get_or_create_settings


def _customer_display_name(customer: Customer) -> str:
    """Public-facing only — unlike orders/service.py's
    get_customer_display_name (an admin-facing helper that falls back to
    guest_phone), a review is shown to every shopper, so a guest's phone
    number must never appear here. A pentest pass found this returned a
    customer's *full* name verbatim ("Priya Ramasamy") to every visitor —
    a DPDP-flavoured over-share for a field nobody asked to publish.
    First name + last initial ("Priya R.") is the same "still a real
    person, not a full dossier" compromise Flipkart/Myntra-style review
    sections already use."""
    if not customer.name:
        return "Verified Buyer"
    parts = customer.name.strip().split()
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0]}."


def validate_review_eligibility(db: Session, *, customer_id: str, payload: ReviewCreateIn) -> OrderItem:
    """Checks-only, no writes — split out from `submit_review` the same
    way `returns/service.py::validate_return_eligibility` is, so the
    router can call this *before* uploading a review photo: a pentest
    pass found the old flow created the `Review` row first and only
    uploaded the photo afterward, so a failed upload (Cloudinary down,
    a transient network error) left the shopper with a permanent,
    photo-less review and no way to ever fix it — `submit_review`'s own
    duplicate check would 409 any retry. Returns the validated
    `OrderItem` so `submit_review` doesn't have to re-fetch it."""
    order_item = db.get(OrderItem, payload.order_item_id)
    if order_item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order item not found")
    order = db.get(Order, order_item.order_id)
    if order is None or order.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order item not found")
    if order.status != OrderStatus.DELIVERED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can only review items from delivered orders")

    existing = db.execute(
        select(Review).where(Review.order_item_id == payload.order_item_id)
    ).scalars().first()  # `.first()`, not `.scalar_one_or_none()` — see RV7's own comment below
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You've already reviewed this item")

    # A pentest pass found a shopper could review an item they'd already
    # returned for a refund — a "verified buyer" review staying up for
    # stock they no longer own and were paid back for. Only a completed
    # (REFUNDED) return blocks a review; a merely REQUESTED/APPROVED one
    # doesn't, so a shopper can still honestly review an item while an
    # exchange/return is pending.
    refunded_return = db.execute(
        select(Return).where(Return.order_item_id == payload.order_item_id, Return.status == ReturnStatus.REFUNDED)
    ).scalar_one_or_none()
    if refunded_return is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This item was returned for a refund and can no longer be reviewed")

    variant = db.get(ProductVariant, order_item.variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product no longer exists for this order item")

    return order_item


def submit_review(db: Session, *, customer_id: str, payload: ReviewCreateIn, photo_url: str | None = None) -> Review:
    """Module 6.1 — verified-purchase only: tied to a specific order item
    whose order has actually been DELIVERED, not just placed. The unique
    constraint on order_item_id is the real enforcement of "one review
    per purchase"; `validate_review_eligibility`'s own check just turns
    the common case into a clean 409 instead of a raw IntegrityError.

    `photo_url` is accepted directly (set by the caller after it has
    already uploaded the file) rather than attached in a second write
    after the fact — see `validate_review_eligibility`'s own comment on
    the upload-ordering bug that fixed.

    Re-validates via `validate_review_eligibility` even though the
    router is expected to have already called it once before any photo
    upload — cheap given the rows are already loaded/cached, and it's
    the only thing guarding the window between that pre-check and this
    actual write.
    """
    order_item = validate_review_eligibility(db, customer_id=customer_id, payload=payload)
    variant = db.get(ProductVariant, order_item.variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product no longer exists for this order item")

    settings_row = get_or_create_settings(db)
    initial_status = ReviewStatus.APPROVED if settings_row.reviews_auto_publish else ReviewStatus.PENDING

    review = Review(
        order_item_id=payload.order_item_id,
        customer_id=customer_id,
        product_id=variant.product_id,
        rating=payload.rating,
        review_text=payload.review_text,
        fit_feedback=payload.fit_feedback,
        photo_url=photo_url,
        status=initial_status,
    )
    try:
        # A pentest pass found submitting the same review twice at once
        # (the exact race class as the returns module's own RT1) raised
        # a raw, unhandled IntegrityError -> 500 instead of the intended
        # 409 — `validate_review_eligibility`'s own check above is the
        # fast common-case path, but can't close the race on its own.
        # Same SAVEPOINT pattern as returns/service.py::request_return.
        with db.begin_nested():
            db.add(review)
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "You've already reviewed this item") from None

    db.commit()
    db.refresh(review)

    if initial_status == ReviewStatus.APPROVED:
        # Auto-published reviews are visible immediately — invalidate the
        # cached PDP fit-feedback aggregation the same way a product edit
        # would (Module 6's Technical Implementation: "cached alongside
        # the product listing cache").
        bump_products_cache_version()
    return review


def list_reviews_admin(db: Session, *, status_filter: ReviewStatus | None = None) -> list[Review]:
    stmt = select(Review).order_by(Review.created_at.desc())
    if status_filter is not None:
        stmt = stmt.where(Review.status == status_filter)
    return list(db.execute(stmt).scalars().all())


def get_review_status(db: Session, review_id: str) -> str | None:
    """The review's current status, for the audit trail's `before` side.
    None when it doesn't exist — `moderate_review` raises the 404."""
    review = db.get(Review, review_id)
    return review.status.value if review is not None else None


def moderate_review(db: Session, review_id: str, *, approve: bool) -> Review:
    """Module 6.2. Does not commit — the caller (reviews/router.py) pairs
    this with its own audit_log row (RBAC-3 pattern).

    Moderation is reversible (F39). It used to 409 on anything that
    wasn't still PENDING, which made the admin UI's own Unpublish
    (approved -> rejected) and Publish (rejected -> approved) actions
    impossible to ever complete — and, worse, left a review approved by
    mistake publicly visible with no way to take it down, since
    `reviews_auto_publish` can approve a review the moment it's
    submitted without a human ever seeing it first.
    """
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")

    was_public = review.status == ReviewStatus.APPROVED
    review.status = ReviewStatus.APPROVED if approve else ReviewStatus.REJECTED
    db.flush()
    # Bump whenever public visibility actually flips, in either
    # direction. The old code bumped only on approve, on the reasoning
    # that "a rejection never was, and never will be, shown" — true only
    # while an approved review could never be un-approved. Now that it
    # can, un-publishing has to invalidate the cached product reviews
    # too, or the review stays live on the PDP until the counter happens
    # to move for some unrelated reason.
    if was_public != approve:
        bump_products_cache_version()
    return review


def review_out(db: Session, review: Review) -> ReviewOut:
    customer = db.get(Customer, review.customer_id)
    return ReviewOut(
        id=review.id, product_id=review.product_id,
        customer_name=_customer_display_name(customer) if customer else "Verified Buyer",
        rating=review.rating, review_text=review.review_text, photo_url=review.photo_url,
        fit_feedback=review.fit_feedback, status=review.status, created_at=review.created_at,
    )


def get_product_reviews(db: Session, product_id: str) -> ProductReviewsOut:
    """Module 6.3 — only APPROVED reviews are ever shown publicly. Cached
    under the same `products` version counter WP04's PLP cache uses, per
    the spec's own note that this aggregation is "cached alongside the
    product listing cache" — a review's moderation changes bump that one
    shared counter (submit_review, moderate_review above) rather than
    inventing a second cache-invalidation scheme."""
    cache_key = f"reviews:v{get_products_cache_version()}:{product_id}"
    cached = cache_get_json(cache_key)
    if cached is not None:
        return ProductReviewsOut.model_validate(cached)

    stmt = (
        select(Review)
        .where(Review.product_id == product_id, Review.status == ReviewStatus.APPROVED)
        .order_by(Review.created_at.desc())
    )
    reviews = db.execute(stmt).scalars().all()

    average_rating = None
    if reviews:
        average_rating = round(sum(r.rating for r in reviews) / len(reviews), 2)

    fit_counts: dict[FitFeedback, int] = {}
    for r in reviews:
        if r.fit_feedback is not None:
            fit_counts[r.fit_feedback] = fit_counts.get(r.fit_feedback, 0) + 1
    total_fit_responses = sum(fit_counts.values())
    fit_aggregate = None
    if total_fit_responses:
        fit_aggregate = FitFeedbackAggregateOut(
            runs_small_percent=round(fit_counts.get(FitFeedback.RUNS_SMALL, 0) / total_fit_responses * 100, 1),
            true_to_size_percent=round(fit_counts.get(FitFeedback.TRUE_TO_SIZE, 0) / total_fit_responses * 100, 1),
            runs_large_percent=round(fit_counts.get(FitFeedback.RUNS_LARGE, 0) / total_fit_responses * 100, 1),
            total_responses=total_fit_responses,
        )

    result = ProductReviewsOut(
        average_rating=average_rating,
        review_count=len(reviews),
        fit_feedback=fit_aggregate,
        reviews=[review_out(db, r) for r in reviews],
    )
    cache_set_json(cache_key, result.model_dump(mode="json"), ttl_seconds=LISTING_CACHE_TTL_SECONDS)
    return result
