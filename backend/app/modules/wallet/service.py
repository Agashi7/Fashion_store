"""Store credit / wallet ledger — Reconciled Spec Module 11.3.

Ref: Master Plan WP13. `post_wallet_entry` is the single place
`customers.wallet_balance` is ever mutated — both the admin manual-adjust
endpoint (wallet/router.py) and the return-resolution store-credit path
(returns/service.py, completing what WP12 left open) go through it, so
the denormalised balance can never drift from the sum of its ledger
entries.
"""
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.customers.models import Customer
from app.modules.wallet.models import WalletLedger, WalletTransactionType


def post_wallet_entry(
    db: Session,
    *,
    customer_id: str,
    entry_type: WalletTransactionType,
    amount: Decimal,
    reason: str,
    staff_id: str,
    order_id: str | None = None,
) -> WalletLedger:
    """Does not commit — the caller pairs this with its own audit_log row
    (RBAC-3 pattern) or, for the return-resolution path, with the rest of
    resolve_return's changes."""
    if amount <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Amount must be positive")

    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")

    current_balance = Decimal(str(customer.wallet_balance))
    if entry_type == WalletTransactionType.DEBIT and current_balance < amount:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Insufficient wallet balance for this debit")

    entry = WalletLedger(
        customer_id=customer_id, order_id=order_id, type=entry_type, amount=amount, reason=reason,
        created_by_staff_id=staff_id,
    )
    db.add(entry)
    customer.wallet_balance = float(
        current_balance + amount if entry_type == WalletTransactionType.CREDIT else current_balance - amount
    )
    db.flush()
    return entry


def list_wallet_ledger(db: Session, customer_id: str) -> list[WalletLedger]:
    stmt = (
        select(WalletLedger)
        .where(WalletLedger.customer_id == customer_id)
        .order_by(WalletLedger.created_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def get_customer_or_404(db: Session, customer_id: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")
    return customer
