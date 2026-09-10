from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.wallet.models import WalletTransactionType


class WalletAdjustIn(BaseModel):
    type: WalletTransactionType
    amount: float = Field(..., gt=0)
    reason: str = Field(..., min_length=1)


class WalletLedgerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_id: str
    order_id: str | None
    type: WalletTransactionType
    amount: float
    reason: str
    created_by_staff_id: str
    created_at: datetime


class WalletStatementOut(BaseModel):
    customer_id: str
    balance: float
    entries: list[WalletLedgerOut]
