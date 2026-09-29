"""Store credit / wallet ledger — Reconciled Spec Module 11.3.

Ref: Master Plan WP13. `post_wallet_entry` is the single place
`customers.wallet_balance` is ever mutated — the admin manual-adjust
endpoint (wallet/router.py), the return-resolution store-credit path
(returns/service.py, completing what WP12 left open), and F57's
checkout-redemption debit (orders/service.py::place_order) all go
through it, so the denormalised balance can never drift from the sum
of its ledger entries.
"""
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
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
    staff_id: str | None,
    order_id: str | None = None,
) -> WalletLedger:
    """Does not commit — the caller pairs this with its own audit_log row
    (RBAC-3 pattern), with the rest of resolve_return's changes, or (F57)
    with the rest of place_order's changes. `staff_id=None` is only valid
    for a customer's own self-service action (currently: redeeming their
    own balance at checkout) — every staff-initiated caller still passes
    a real id."""
    if amount <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Amount must be positive")

    # `with_for_update()`, not `db.get` — a pentest pass found this was a
    # plain read-check-write with no lock: two changes for the same
    # customer overlapping (two debits racing the same "enough balance?"
    # check, or two credits each computing their new total from the same
    # stale read) could either overdraw the wallet or silently lose one
    # side's credit from the cached `wallet_balance`, breaking this
    # module's own "can never drift from the ledger" invariant. Row-locked
    # the same way returns/service.py::resolve_return locks the Return row
    # before its own re-check — the second call blocks until the first
    # commits, then re-reads the real balance.
    #
    # `execution_options(populate_existing=True)` is not optional here:
    # wallet/router.py's admin_adjust_wallet already loaded this same
    # Customer via get_customer_or_404 (unlocked) before calling this
    # function, so it's sitting in the session's identity map. Without
    # populate_existing, SQLAlchemy hands back that already-cached object
    # once the lock clears instead of overwriting it with the row this
    # SELECT just (re-)read — silently reintroducing the exact
    # stale-balance race the lock exists to close. Caught live against
    # real Postgres, not in the test suite: two concurrent 60 debits
    # against a 100 balance both succeeded (ending at 40, not one
    # correctly rejected) until this was added.
    customer = db.execute(
        select(Customer)
        .where(Customer.id == customer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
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


def list_wallet_ledger(
    db: Session, customer_id: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[WalletLedger], int]:
    base = WalletLedger.customer_id == customer_id
    total = db.execute(select(func.count()).select_from(WalletLedger).where(base)).scalar_one()
    stmt = (
        select(WalletLedger)
        .where(base)
        .order_by(WalletLedger.created_at.desc(), WalletLedger.id)
        .limit(limit)
        .offset(offset)
    )
    return list(db.execute(stmt).scalars().all()), total


def get_customer_or_404(db: Session, customer_id: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")
    return customer
