from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.returns.models import RefundType, ReturnReason, ReturnStatus


class ReturnResolveIn(BaseModel):
    approve: bool
    refund_type: RefundType | None = Field(
        default=None,
        description="Defaults per REV-3 if omitted: gateway refund for prepaid orders, store credit for COD",
    )
    note: str | None = Field(default=None, max_length=2000)


class ReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    order_item_id: str
    reason: ReturnReason
    photo_url: str | None
    status: ReturnStatus
    refund_type: RefundType | None
    resolution_note: str | None
    requested_at: datetime
    resolved_at: datetime | None
    gateway_refund_id: str | None
