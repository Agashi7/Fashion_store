from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.logistics.models import CODRemittanceStatus


class MarkCollectedIn(BaseModel):
    collected_amount: float = Field(..., gt=0)
    courier_partner: str | None = Field(
        default=None, description="Defaults to the order's assigned courier if omitted"
    )


class RecordRemittanceIn(BaseModel):
    remitted_amount: float = Field(..., gt=0)


class CODRemittanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    collected_amount: float | None
    collected_at: datetime | None
    remitted_amount: float | None
    remitted_at: datetime | None
    courier_partner: str | None
    status: CODRemittanceStatus
    expected_amount: float
