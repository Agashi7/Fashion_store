from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.reviews.models import FitFeedback, ReviewStatus


class ReviewCreateIn(BaseModel):
    order_item_id: str
    rating: int = Field(..., ge=1, le=5)
    review_text: str = Field(..., min_length=1)
    fit_feedback: FitFeedback | None = None


class ReviewModerateIn(BaseModel):
    approve: bool


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str
    customer_id: str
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
