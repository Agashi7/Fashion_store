"""Verified-purchase review submission + admin moderation queue —
Reconciled Spec Module 6.1/6.2. The public "show reviews on the PDP"
endpoint (Module 6.3) lives on the products router
(`GET /products/{slug}/reviews`), keyed by the same slug the rest of the
PDP uses, rather than here.
"""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db, require_any_staff
from app.core.media import read_and_validate_image_upload, upload_image
from app.modules.audit.service import record_audit
from app.modules.customers.models import Customer
from app.modules.reviews import service
from app.modules.reviews.models import FitFeedback, ReviewStatus
from app.modules.reviews.schemas import ReviewCreateIn, ReviewModerateIn, ReviewOut
from app.modules.staff.models import Staff

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.post("", response_model=ReviewOut, status_code=status.HTTP_201_CREATED)
async def submit_review(
    order_item_id: str = Form(...),
    rating: int = Form(..., ge=1, le=5),
    # `max_length` mirrors ReviewCreateIn.review_text's own bound — a
    # pentest pass found a 2MB submission was accepted outright with no
    # cap anywhere in the request path.
    review_text: str = Form(..., min_length=1, max_length=5000),
    fit_feedback: FitFeedback | None = Form(default=None),
    photo: UploadFile | None = File(default=None),
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> ReviewOut:
    # Validated as raw Form fields above (ge/le, min/max_length) rather
    # than by constructing ReviewCreateIn from unchecked input — a
    # ValidationError from a Pydantic model built by hand inside a route
    # body isn't caught by FastAPI's request-validation handling the way
    # a declared parameter's is, so it would surface as a raw 500, not a
    # clean 422. The whitespace-only check `ReviewCreateIn`'s own
    # validator does can't be expressed as a `Form(...)` constraint, so
    # it's repeated here explicitly for the same reason.
    if not review_text.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Review text cannot be empty")
    payload = ReviewCreateIn(
        order_item_id=order_item_id, rating=rating, review_text=review_text, fit_feedback=fit_feedback
    )
    # A pentest pass found the photo previously uploaded *after* the
    # review row was already created and committed — a failed upload
    # (Cloudinary down, a transient network error) left the shopper
    # stuck with a permanent, photo-less review and no way to retry
    # (submit_review's own duplicate check 409s any second attempt).
    # Validating — and uploading — before the review is ever created
    # means a failure here leaves nothing behind to get stuck with.
    service.validate_review_eligibility(db, customer_id=customer.id, payload=payload)
    photo_url = None
    if photo is not None:
        contents = await read_and_validate_image_upload(photo)
        photo_url = upload_image(contents, folder=f"reviews/{order_item_id}")
    review = service.submit_review(db, customer_id=customer.id, payload=payload, photo_url=photo_url)
    return service.review_out(db, review)


@router.get("/admin", response_model=list[ReviewOut], dependencies=[Depends(require_any_staff)])
def admin_list_reviews(
    db: Session = Depends(get_db), review_status: ReviewStatus | None = Query(default=None, alias="status")
) -> list[ReviewOut]:
    reviews = service.list_reviews_admin(db, status_filter=review_status)
    return [service.review_out(db, r) for r in reviews]


@router.patch("/admin/{review_id}/moderate", response_model=ReviewOut)
def admin_moderate_review(
    review_id: str,
    payload: ReviewModerateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> ReviewOut:
    before_status = service.get_review_status(db, review_id)
    review = service.moderate_review(db, review_id, approve=payload.approve)
    record_audit(
        # `before` matters now that moderation is reversible (F39): the
        # audit trail has to show an approved -> rejected takedown as
        # something distinct from a first-time rejection.
        db, staff=acting_staff, action="review.moderate", entity_type="review", entity_id=review.id,
        before={"status": before_status},
        after={"status": review.status.value},
    )
    db.commit()
    db.refresh(review)
    return service.review_out(db, review)
