"""Store credit / wallet endpoints — Reconciled Spec Module 11.3.

Viewing a wallet (customer's own, or staff looking up any customer's) is
`require_any_staff` for the admin side — same as order fulfillment.
Manually crediting or debiting one is Owner-only: unlike an order status
change, which is bounded by the state machine, a wallet credit is
unbounded free money with no built-in guardrail against misuse, closer
in kind to the "financial reports and sensitive settings" Module 13.1
reserves for the Owner than to day-to-day order/stock management. The
return-resolution store-credit path (returns/service.py) is not this
endpoint — it's staff processing a legitimate return, not a discretionary
handout, so it stays `require_any_staff` there, unchanged from WP12.
"""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_optional_customer, require_any_staff, require_owner
from app.modules.audit.service import record_audit
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff
from app.modules.wallet import service
from app.modules.wallet.schemas import (
    WalletAdjustIn,
    WalletCustomerLedgerOut,
    WalletCustomerStatementOut,
    WalletLedgerOut,
    WalletStatementOut,
)

router = APIRouter(prefix="/wallet", tags=["wallet"])


def _statement(db: Session, customer: Customer, *, limit: int = 100, offset: int = 0) -> WalletStatementOut:
    entries, total = service.list_wallet_ledger(db, customer.id, limit=limit, offset=offset)
    return WalletStatementOut(
        customer_id=customer.id, balance=float(customer.wallet_balance), entries=[WalletLedgerOut.model_validate(row) for row in entries], total_entries=total
    )


@router.get("", response_model=WalletCustomerStatementOut)
def get_my_wallet(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> WalletCustomerStatementOut:
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    entries, total = service.list_wallet_ledger(db, customer.id, limit=limit, offset=offset)
    return WalletCustomerStatementOut(
        customer_id=customer.id, balance=float(customer.wallet_balance), entries=[WalletCustomerLedgerOut.model_validate(row) for row in entries], total_entries=total
    )


@router.get(
    "/admin/customers/{customer_id}", response_model=WalletStatementOut, dependencies=[Depends(require_any_staff)]
)
def admin_get_customer_wallet(
    customer_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> WalletStatementOut:
    customer = service.get_customer_or_404(db, customer_id)
    return _statement(db, customer, limit=limit, offset=offset)


@router.post("/admin/customers/{customer_id}/adjust", response_model=WalletStatementOut)
def admin_adjust_wallet(
    customer_id: str,
    payload: WalletAdjustIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
) -> WalletStatementOut:
    customer = service.get_customer_or_404(db, customer_id)
    before_balance = customer.wallet_balance
    entry = service.post_wallet_entry(
        db, customer_id=customer_id, entry_type=payload.type, amount=Decimal(str(payload.amount)),
        reason=payload.reason, staff_id=acting_staff.id,
    )
    record_audit(
        db, staff=acting_staff, action="wallet.adjust", entity_type="wallet_ledger", entity_id=entry.id,
        before={"balance": float(before_balance)},
        after={"type": payload.type.value, "amount": payload.amount, "reason": payload.reason, "balance": float(customer.wallet_balance)},
    )
    db.commit()
    db.refresh(customer)
    return _statement(db, customer)
