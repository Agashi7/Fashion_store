from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.logistics.models import CODRemittanceStatus


# A pentest pass found these had no upper bound — the backing columns
# are `Numeric(10, 2)` (logistics/models.py), which can only hold values
# that round to strictly less than 10**8; anything at or above that
# overflowed at the database level as a raw, uncaught error instead of
# a clean validation one.
_MAX_AMOUNT = 99_999_999.99


class MarkCollectedIn(BaseModel):
    collected_amount: float = Field(..., gt=0, le=_MAX_AMOUNT)
    courier_partner: str | None = Field(
        default=None, max_length=100, description="Defaults to the order's assigned courier if omitted"
    )


class RecordRemittanceIn(BaseModel):
    remitted_amount: float = Field(..., gt=0, le=_MAX_AMOUNT)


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
