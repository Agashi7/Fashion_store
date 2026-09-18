from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.modules.marketing.models import BroadcastStatus, BroadcastTargetSegment


class BroadcastCreateIn(BaseModel):
    message_template: str
    target_segment: BroadcastTargetSegment = BroadcastTargetSegment.ALL_OPTED_IN
    scheduled_at: datetime | None = None  # None, or a time already in the past, means "send as soon as dispatched"


class BroadcastOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    message_template: str
    target_segment: BroadcastTargetSegment
    scheduled_at: datetime | None
    sent_count: int
    target_count: int | None
    status: BroadcastStatus
    created_at: datetime
    updated_at: datetime
