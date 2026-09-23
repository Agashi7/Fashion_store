from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.reviews.models import FitFeedback, ReviewStatus


class ReviewCreateIn(BaseModel):
    order_item_id: str
    rating: int = Field(..., ge=1, le=5)
    # A pentest pass found this accepted a whitespace-only submission
    # (`min_length=1` is satisfied by a single space) and an unbounded
    # one (a 2MB "review" was accepted outright). `max_length` bounds
    # the raw size; the validator below rejects whitespace-only text
    # and normalises the stored value by stripping it.
    review_text: str = Field(..., min_length=1, max_length=5000)
    fit_feedback: FitFeedback | None = None

    @field_validator("review_text")
    @classmethod
    def _reject_whitespace_only(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Review text cannot be empty")
        return stripped


class ReviewModerateIn(BaseModel):
    approve: bool


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str
    # A pentest pass found this leaked the reviewer's internal account
    # ID to every visitor on a public endpoint, with no reason to be
    # public in the first place — the admin moderation UI's own only
    # use of it (a deterministic per-review avatar colour) works just
    # as well keyed off `id` instead, so it's dropped here rather than
    # kept "just for staff": there's no staff-only variant of this
    # schema to keep it in, and it was never used for anything staff
    # actually need to look a customer up by.
    customer_name: str
    rating: int
    review_text: str
    photo_url: str | None
    fit_feedback: FitFeedback | None
    status: ReviewStatus
    created_at: datetime


class FitFeedbackAggregateOut(BaseModel):
    runs_small_percent: float
    true_to_size_percent: float
    runs_large_percent: float
    total_responses: int


class ProductReviewsOut(BaseModel):
    average_rating: float | None
    review_count: int
    fit_feedback: FitFeedbackAggregateOut | None
    reviews: list[ReviewOut]
