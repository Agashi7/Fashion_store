from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.modules.compliance.models import DataRequestStatus, DataRequestType


class DataRequestCreateIn(BaseModel):
    type: DataRequestType


class RejectDataRequestIn(BaseModel):
    # A pentest pass found this accepted a whitespace-only reason
    # (`min_length=1` is satisfied by a single space) and an unbounded
    # one (a 100,000-character reason was accepted outright). Same fix
    # as reviews/schemas.py::ReviewCreateIn.review_text: `max_length`
    # bounds the raw size, the validator below rejects whitespace-only
    # text and normalises the stored value by stripping it.
    reason: str = Field(..., min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reject_whitespace_only(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Reason cannot be empty")
        return stripped


class DataRequestOut(BaseModel):
    id: str
    customer_id: str
    type: DataRequestType
    status: DataRequestStatus
    requested_at: datetime
    due_at: datetime
    is_overdue: bool
    completed_at: datetime | None
    handled_by_staff_id: str | None
    resolution_note: str | None
