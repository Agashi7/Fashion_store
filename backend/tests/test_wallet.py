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

    entries = wallet_service.list_wallet_ledger(db_session, customer.id)
    assert [e.reason for e in entries] == ["Second", "First"]
    assert all(isinstance(e, WalletLedger) for e in entries)
