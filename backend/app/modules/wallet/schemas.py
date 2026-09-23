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
    # F57 — a customer's own checkout-redemption debit has no staff
    # behind it (see wallet_ledger.created_by_staff_id's own comment).
    created_by_staff_id: str | None
    created_at: datetime


class WalletStatementOut(BaseModel):
    customer_id: str
    balance: float
    entries: list[WalletLedgerOut]
