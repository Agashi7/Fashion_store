from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.wallet.models import WalletTransactionType


class WalletAdjustIn(BaseModel):
    type: WalletTransactionType
    amount: float = Field(..., gt=0, le=1_000_000)
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("reason must not be blank")
        return v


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


class WalletCustomerLedgerOut(BaseModel):
    """Customer-facing ledger row — deliberately omits created_by_staff_id,
    which would leak internal staff identifiers to shoppers."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_id: str
    order_id: str | None
    type: WalletTransactionType
    amount: float
    reason: str
    created_at: datetime


class WalletStatementOut(BaseModel):
    customer_id: str
    balance: float
    entries: list[WalletLedgerOut]
    total_entries: int = 0


class WalletCustomerStatementOut(BaseModel):
    customer_id: str
    balance: float
    entries: list[WalletCustomerLedgerOut]
    total_entries: int = 0
