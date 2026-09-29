"""Wallet — Master Plan WP13: wallet_ledger + customers.wallet_balance sync."""
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole
from app.modules.wallet import service as wallet_service
from app.modules.wallet.models import WalletLedger, WalletTransactionType


def _make_customer(db_session, phone="+919666600001", wallet_balance=0.0) -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True, wallet_balance=wallet_balance)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _make_staff_id(db_session, phone="+919666699001") -> str:
    staff = Staff(name="Owner", phone=phone, password_hash="x", role=StaffRole.OWNER)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff.id


def test_credit_increases_balance_and_creates_ledger_entry(db_session):
    customer = _make_customer(db_session)
    staff_id = _make_staff_id(db_session)

    entry = wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.CREDIT,
        amount=Decimal("250"), reason="Goodwill credit", staff_id=staff_id,
    )
    db_session.commit()
    db_session.refresh(customer)

    assert float(customer.wallet_balance) == 250
    assert entry.type == WalletTransactionType.CREDIT
    assert entry.created_by_staff_id == staff_id


def test_debit_decreases_balance(db_session):
    customer = _make_customer(db_session, phone="+919666600002", wallet_balance=500)
    staff_id = _make_staff_id(db_session, phone="+919666699002")

    wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.DEBIT,
        amount=Decimal("200"), reason="Redeemed at checkout", staff_id=staff_id,
    )
    db_session.commit()
    db_session.refresh(customer)

    assert float(customer.wallet_balance) == 300


def test_debit_exceeding_balance_raises_400(db_session):
    customer = _make_customer(db_session, phone="+919666600003", wallet_balance=100)
    staff_id = _make_staff_id(db_session, phone="+919666699003")

    with pytest.raises(HTTPException) as exc_info:
        wallet_service.post_wallet_entry(
            db_session, customer_id=customer.id, entry_type=WalletTransactionType.DEBIT,
            amount=Decimal("150"), reason="Over-debit", staff_id=staff_id,
        )
    assert exc_info.value.status_code == 400
    db_session.refresh(customer)
    assert float(customer.wallet_balance) == 100  # unchanged


def test_non_positive_amount_raises_400(db_session):
    customer = _make_customer(db_session, phone="+919666600004")
    staff_id = _make_staff_id(db_session, phone="+919666699004")

    with pytest.raises(HTTPException) as exc_info:
        wallet_service.post_wallet_entry(
            db_session, customer_id=customer.id, entry_type=WalletTransactionType.CREDIT,
            amount=Decimal("0"), reason="Zero", staff_id=staff_id,
        )
    assert exc_info.value.status_code == 400


def test_post_entry_for_missing_customer_404s(db_session):
    staff_id = _make_staff_id(db_session, phone="+919666699005")
    with pytest.raises(HTTPException) as exc_info:
        wallet_service.post_wallet_entry(
            db_session, customer_id="does-not-exist", entry_type=WalletTransactionType.CREDIT,
            amount=Decimal("50"), reason="x", staff_id=staff_id,
        )
    assert exc_info.value.status_code == 404


def test_list_wallet_ledger_orders_newest_first(db_session):
    customer = _make_customer(db_session, phone="+919666600006")
    staff_id = _make_staff_id(db_session, phone="+919666699006")

    wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.CREDIT,
        amount=Decimal("100"), reason="First", staff_id=staff_id,
    )
    db_session.commit()
    wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.CREDIT,
        amount=Decimal("50"), reason="Second", staff_id=staff_id,
    )
    db_session.commit()

    entries, _total = wallet_service.list_wallet_ledger(db_session, customer.id)
    assert [e.reason for e in entries] == ["Second", "First"]
    assert all(isinstance(e, WalletLedger) for e in entries)


# --- W1 pentest fix: concurrent balance updates race the same customer ----

def test_post_wallet_entry_locks_the_customer_row_for_update(db_session, monkeypatch):
    """A pentest pass found this was a plain db.get() read-check-write with
    no lock: two overlapping adjustments for the same customer (two debits
    racing the same "enough balance?" check, or two credits each computing
    their new total from the same stale read) could overdraw the wallet or
    silently lose one side's credit, breaking this module's own "the
    denormalised balance can never drift from the ledger" invariant.
    SQLite's single-writer model won't reproduce the actual race live
    (confirmed during the pentest probe), so this pins the fix at the
    query level: the customer lookup must carry FOR UPDATE, the same guard
    returns/service.py::resolve_return already relies on for its own
    row-locked re-check."""
    customer = _make_customer(db_session, phone="+919666600007", wallet_balance=100)
    staff_id = _make_staff_id(db_session, phone="+919666699007")

    real_execute = db_session.execute
    captured = {}

    def capturing_execute(stmt, *args, **kwargs):
        if getattr(stmt, "_for_update_arg", None) is not None:
            captured["locked_customer_query"] = True
        return real_execute(stmt, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", capturing_execute)

    wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.DEBIT,
        amount=Decimal("30"), reason="Concurrency-safety check", staff_id=staff_id,
    )

    assert captured.get("locked_customer_query") is True


def test_locked_reread_overwrites_an_already_cached_customer_object(db_session, db_engine):
    """wallet/router.py's admin_adjust_wallet loads the Customer once
    (unlocked, via get_customer_or_404) *before* calling
    post_wallet_entry — so by the time this function's own locked SELECT
    runs, the object is already sitting in the session's identity map,
    loaded but not expired. A pentest pass, caught only by testing live
    against real Postgres (not by the original SQLite test suite), found
    the with_for_update() re-select alone wasn't enough: SQLAlchemy
    handed back that already-cached object as-is instead of refreshing
    it from the freshly-locked row, silently reintroducing the
    stale-balance race. Reproduced here with a second, independent
    session on the same engine — the same technique
    test_returns.py's own concurrent-approval tests use — so the first
    session's identity map is genuinely stale, not merely unexpired
    within a single session."""
    from sqlalchemy.orm import sessionmaker

    customer = _make_customer(db_session, phone="+919666600009", wallet_balance=100)
    staff_id = _make_staff_id(db_session, phone="+919666699009")

    # Mirrors admin_adjust_wallet's own pre-load via get_customer_or_404 —
    # puts `customer` in db_session's identity map, loaded and unexpired.
    preloaded = wallet_service.get_customer_or_404(db_session, customer.id)
    assert preloaded is customer
    assert float(customer.wallet_balance) == 100

    # A concurrent debit, on its own independent session/connection,
    # actually commits before db_session's own locked read runs.
    OtherSession = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    other = OtherSession()
    try:
        other_customer = other.get(Customer, customer.id)
        other.add(
            WalletLedger(
                customer_id=customer.id, type=WalletTransactionType.DEBIT,
                amount=Decimal("80"), reason="Concurrent winner", created_by_staff_id=staff_id,
            )
        )
        other_customer.wallet_balance = 20.0
        other.commit()
    finally:
        other.close()

    # db_session's own copy of `customer` is still the pre-loaded,
    # unexpired object showing the pre-race balance of 100 — exactly the
    # state admin_adjust_wallet leaves it in before calling
    # post_wallet_entry.
    assert float(customer.wallet_balance) == 100

    with pytest.raises(HTTPException) as exc_info:
        wallet_service.post_wallet_entry(
            db_session, customer_id=customer.id, entry_type=WalletTransactionType.DEBIT,
            amount=Decimal("50"), reason="Must see the fresh 20, not the stale 100", staff_id=staff_id,
        )
    assert exc_info.value.status_code == 400


def test_concurrent_debit_uses_fresh_balance_not_a_stale_read(db_session, monkeypatch):
    """Simulates two debits racing the same customer: a concurrent debit
    "wins" the lock first and commits its own change between this call
    acquiring the lock and reading the balance — injected here at the
    point the FOR UPDATE select executes, since SQLite can't reproduce
    real blocking. Before the fix, a plain db.get() gave no guarantee the
    read was tied to the lock; after it, this call must recompute from
    the fresh, post-race balance and correctly refuse to overdraw rather
    than acting on the balance it saw when it started."""
    customer = _make_customer(db_session, phone="+919666600008", wallet_balance=100)
    staff_id = _make_staff_id(db_session, phone="+919666699008")

    real_execute = db_session.execute
    calls = {"n": 0}

    def racing_execute(stmt, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            # A concurrent debit "wins" and commits its own change to the
            # ledger + cached balance before this call's own read lands.
            db_session.add(
                WalletLedger(
                    customer_id=customer.id, type=WalletTransactionType.DEBIT,
                    amount=Decimal("80"), reason="Concurrent winner", created_by_staff_id=staff_id,
                )
            )
            customer.wallet_balance = 20.0
            db_session.flush()
        return real_execute(stmt, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", racing_execute)

    with pytest.raises(HTTPException) as exc_info:
        wallet_service.post_wallet_entry(
            db_session, customer_id=customer.id, entry_type=WalletTransactionType.DEBIT,
            amount=Decimal("50"), reason="Loses the race", staff_id=staff_id,
        )
    assert exc_info.value.status_code == 400
    db_session.refresh(customer)
    assert float(customer.wallet_balance) == 20  # the racing debit's change, untouched by the rejected one
