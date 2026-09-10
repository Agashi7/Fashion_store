"""Compliance — Master Plan WP18: data_requests workflow (Module 5.4),
30-day SLA (Open Question #9).
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.core.security import hash_password
from app.core.time import utcnow
from app.modules.compliance import service as compliance_service
from app.modules.compliance.models import DataRequest, DataRequestStatus, DataRequestType
from app.modules.customers.models import Address, Customer
from app.modules.staff.models import Staff, StaffRole
from app.modules.wallet import service as wallet_service
from app.modules.wallet.models import WalletTransactionType


def _make_customer(db_session, phone="+919555500001") -> Customer:
    customer = Customer(phone=phone, name="Test Customer", email=f"{phone}@example.com", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _make_staff_id(db_session, phone="+919555599001") -> str:
    staff = Staff(name="Owner", phone=phone, password_hash=hash_password("x"), role=StaffRole.OWNER)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff.id


def test_create_data_request_creates_pending(db_session):
    customer = _make_customer(db_session)
    request = compliance_service.create_data_request(
        db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT
    )
    assert request.status == DataRequestStatus.PENDING
    assert request.type == DataRequestType.EXPORT


def test_duplicate_pending_request_conflicts(db_session):
    customer = _make_customer(db_session, phone="+919555500002")
    compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    with pytest.raises(HTTPException) as exc_info:
        compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    assert exc_info.value.status_code == 409


def test_can_create_different_type_while_one_pending(db_session):
    customer = _make_customer(db_session, phone="+919555500003")
    compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    deletion = compliance_service.create_data_request(
        db_session, customer_id=customer.id, request_type=DataRequestType.DELETION
    )
    assert deletion.type == DataRequestType.DELETION


def test_list_my_data_requests_only_own(db_session):
    mine = _make_customer(db_session, phone="+919555500004")
    other = _make_customer(db_session, phone="+919555500005")
    compliance_service.create_data_request(db_session, customer_id=mine.id, request_type=DataRequestType.EXPORT)
    compliance_service.create_data_request(db_session, customer_id=other.id, request_type=DataRequestType.EXPORT)

    mine_requests = compliance_service.list_my_data_requests(db_session, mine.id)
    assert len(mine_requests) == 1
    assert mine_requests[0].customer_id == mine.id


def test_due_at_and_is_overdue_computation(db_session):
    customer = _make_customer(db_session, phone="+919555500006")
    fresh = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    fresh_out = compliance_service.data_request_out(fresh)
    assert fresh_out.is_overdue is False
    assert fresh_out.due_at == fresh.requested_at + timedelta(days=30)

    stale = db_session.get(DataRequest, fresh.id)
    stale.requested_at = utcnow() - timedelta(days=31)
    db_session.commit()
    stale_out = compliance_service.data_request_out(stale)
    assert stale_out.is_overdue is True


def test_reject_data_request_sets_status_and_note(db_session):
    customer = _make_customer(db_session, phone="+919555500007")
    staff_id = _make_staff_id(db_session)
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)

    rejected = compliance_service.reject_data_request(db_session, request.id, staff_id=staff_id, reason="Could not verify identity")
    db_session.commit()
    assert rejected.status == DataRequestStatus.REJECTED
    assert rejected.resolution_note == "Could not verify identity"
    assert rejected.handled_by_staff_id == staff_id


def test_cannot_reject_already_resolved_request(db_session):
    customer = _make_customer(db_session, phone="+919555500008")
    staff_id = _make_staff_id(db_session, phone="+919555599002")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    compliance_service.reject_data_request(db_session, request.id, staff_id=staff_id, reason="x")
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.reject_data_request(db_session, request.id, staff_id=staff_id, reason="y")
    assert exc_info.value.status_code == 409


def test_complete_export_request_returns_data_and_marks_completed(db_session):
    customer = _make_customer(db_session, phone="+919555500009")
    staff_id = _make_staff_id(db_session, phone="+919555599003")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)

    updated, export_data = compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    assert updated.status == DataRequestStatus.COMPLETED
    assert updated.completed_at is not None
    assert export_data["profile"]["id"] == customer.id
    assert export_data["profile"]["phone"] == customer.phone
    assert "password_hash" not in export_data["profile"]


def test_complete_export_request_wrong_type_400s(db_session):
    customer = _make_customer(db_session, phone="+919555500010")
    staff_id = _make_staff_id(db_session, phone="+919555599004")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 400


def test_complete_deletion_request_anonymizes_customer_and_deletes_addresses(db_session):
    customer = _make_customer(db_session, phone="+919555500011")
    db_session.add(Address(customer_id=customer.id, line1="1 Main St", city="Kovilpatti", state="Tamil Nadu", pincode="628501"))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599005")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    updated = compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    db_session.refresh(customer)

    assert updated.status == DataRequestStatus.COMPLETED
    assert customer.name is None
    assert customer.email is None
    assert customer.phone == f"deleted-{customer.id[:8]}"
    assert len(customer.phone) <= 20  # fits customers.phone's String(20) column
    assert customer.password_hash is None
    assert customer.is_active is False
    assert db_session.query(Address).filter_by(customer_id=customer.id).count() == 0


def test_complete_deletion_request_wrong_type_400s(db_session):
    customer = _make_customer(db_session, phone="+919555500012")
    staff_id = _make_staff_id(db_session, phone="+919555599006")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 400


def test_build_customer_export_includes_wallet_entries(db_session):
    customer = _make_customer(db_session, phone="+919555500013")
    staff_id = _make_staff_id(db_session, phone="+919555599007")
    wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.CREDIT,
        amount=Decimal("100"), reason="Goodwill", staff_id=staff_id,
    )
    db_session.commit()

    export_data = compliance_service.build_customer_export(db_session, customer.id)
    assert len(export_data["wallet_ledger"]) == 1
    assert export_data["wallet_ledger"][0]["amount"] == 100
