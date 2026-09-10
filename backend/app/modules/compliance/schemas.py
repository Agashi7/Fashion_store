from datetime import datetime

from pydantic import BaseModel, Field

from app.modules.compliance.models import DataRequestStatus, DataRequestType


class DataRequestCreateIn(BaseModel):
    type: DataRequestType


class RejectDataRequestIn(BaseModel):
    reason: str = Field(..., min_length=1)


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
