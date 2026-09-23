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
from app.modules.notifications.models import EmailLog
from app.modules.orders.models import Order
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.staff.models import Staff, StaffRole
from app.modules.wallet import service as wallet_service
from app.modules.wallet.models import WalletTransactionType
from app.modules.whatsapp.models import WhatsAppLog
from app.modules.wishlist.models import Wishlist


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


def _seed_variant(db_session, slug="wishlist-item"):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug=slug, category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Blue", sku=f"SKU-{slug}", price=500, stock_qty=5)],
        ),
    )
    return product.variants[0]


# --- C1: deletion must not raw-500 when an address is still referenced -----
# --- by an order (orders.address_id is NOT NULL, no cascade) ---------------


def test_complete_deletion_request_redacts_address_referenced_by_an_order(db_session):
    """A pentest pass found this unconditionally deleted every address,
    even ones an order's own address_id still points to — the DELETE
    hit that foreign key and raw-500'd on a real Postgres run (SQLite
    doesn't enforce it the same way), leaving the whole request stuck
    PENDING and the account still active."""
    customer = _make_customer(db_session, phone="+919555500020")
    address = Address(customer_id=customer.id, line1="1 Main St", landmark="Near Bus Stand", city="Kovilpatti", state="Tamil Nadu", pincode="628501")
    db_session.add(address)
    db_session.flush()
    db_session.add(Order(customer_id=customer.id, address_id=address.id, subtotal=1000, total=1050, tax_type="intra_state"))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599020")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    updated = compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    db_session.refresh(address)

    assert updated.status == DataRequestStatus.COMPLETED
    # Still exists (the order needs it) but no longer identifying.
    assert db_session.query(Address).filter_by(id=address.id).count() == 1
    assert address.line1 == "Redacted"
    assert address.landmark is None
    assert address.is_default is False


def test_complete_deletion_request_still_deletes_unreferenced_addresses(db_session):
    """An address never used by any order has no retention reason and
    is still deleted outright, same as before this fix."""
    customer = _make_customer(db_session, phone="+919555500021")
    db_session.add(Address(customer_id=customer.id, line1="Unused Address", city="Kovilpatti", state="Tamil Nadu", pincode="628501"))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599021")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    assert db_session.query(Address).filter_by(customer_id=customer.id).count() == 0


# --- C2: concurrent request creation must not bypass the pending dedup -----


def test_concurrent_create_data_request_race_is_caught_cleanly(db_session, db_engine, monkeypatch):
    """A pentest pass found two submissions fired at once (a double-tap
    is enough) both pass the "any pending request of this type?" check
    and both insert — a third submission then crashed outright, since
    nothing downstream expected more than one pending row per
    (customer, type).

    Simulated with a genuinely separate session (same technique as
    wallet/test_wallet.py's own identity-map staleness test): the
    "concurrent" submission commits on its own connection right after
    this call's own "any pending?" check already ran (and correctly saw
    nothing) but before this call's own insert — the exact interleaving
    two real concurrent requests would race into. Injecting into
    *this* session instead (flush() on db_session itself) wouldn't
    isolate the fix under test: it would make this call's own check see
    the duplicate too, so even a plain 409 from the pre-existing Python
    check (present before this fix, and on its own not enough — see the
    bug report) would make the test pass without the database
    constraint or the SAVEPOINT actually being exercised."""
    from sqlalchemy.orm import sessionmaker

    customer = _make_customer(db_session, phone="+919555500022")

    real_execute = db_session.execute
    calls = {"n": 0}

    def racing_execute(stmt, *args, **kwargs):
        calls["n"] += 1
        result = real_execute(stmt, *args, **kwargs)
        if calls["n"] == 1:
            other_session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)()
            try:
                other_session.add(DataRequest(customer_id=customer.id, type=DataRequestType.EXPORT))
                other_session.commit()
            finally:
                other_session.close()
        return result

    monkeypatch.setattr(db_session, "execute", racing_execute)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    assert exc_info.value.status_code == 409

    pending_count = (
        db_session.query(DataRequest)
        .filter_by(customer_id=customer.id, type=DataRequestType.EXPORT, status=DataRequestStatus.PENDING)
        .count()
    )
    assert pending_count == 1  # the race resolved to exactly one pending row, not two


# --- C3: concurrent owner actions on the same request must not both land ---


def test_concurrent_reject_and_anonymize_do_not_both_succeed(db_session, monkeypatch):
    """A pentest pass found two concurrent owner actions on the same
    request (a reject and an anonymize, double-clicked or fired from two
    tabs) could both pass the "still pending?" check and both act —
    proved live, a request left the account anonymised while its own
    status still read "Rejected".

    Simulated here by committing the "concurrent" reject *before* this
    call's own locked SELECT runs — real Postgres row locking would
    make this call block until that commit, then see this exact state
    on its own re-read. Injecting after the SELECT (the pattern
    test_returns.py's own concurrent-approval test uses) doesn't work
    here: that lock query uses `execution_options(populate_existing=True)`
    (the fix the wallet pentest round's own live-Postgres run forced —
    see wallet/service.py::post_wallet_entry's identical comment), which
    means a post-SELECT in-Python mutation gets overwritten right back
    by the *pre*-mutation row the SELECT already buffered, once the
    caller actually extracts it via scalar_one_or_none()."""
    customer = _make_customer(db_session, phone="+919555500023")
    staff_id = _make_staff_id(db_session, phone="+919555599023")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    real_execute = db_session.execute
    calls = {"n": 0}

    def racing_execute(stmt, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            # A concurrent reject "wins" and commits before this call's
            # own locked SELECT actually runs.
            request.status = DataRequestStatus.REJECTED
            request.resolution_note = "Rejected by a concurrent request"
            db_session.flush()
        return real_execute(stmt, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", racing_execute)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 409

    db_session.refresh(customer)
    assert customer.name == "Test Customer"  # untouched — anonymize never ran
    assert request.status == DataRequestStatus.REJECTED  # the reject's outcome stands


# --- C4: anonymization must clear the avatar and redact linked logs --------


def test_complete_deletion_request_clears_avatar_and_redacts_notification_logs(db_session):
    """A pentest pass found two other identifying things survived
    anonymisation: the account's avatar photo, and the original
    email/phone snapshotted independently on this customer's own
    notification send logs (EmailLog.to_email / WhatsAppLog.phone)."""
    customer = _make_customer(db_session, phone="+919555500024")
    customer.avatar_url = "https://cdn.example.com/avatar123.jpg"
    db_session.add(EmailLog(customer_id=customer.id, to_email=customer.email, template_name="order_confirmation"))
    db_session.add(WhatsAppLog(customer_id=customer.id, phone=customer.phone, template_name="order_confirmation"))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599024")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    db_session.refresh(customer)

    assert customer.avatar_url is None
    email_log = db_session.query(EmailLog).filter_by(customer_id=customer.id).one()
    assert email_log.to_email == f"{customer.phone}@redacted.invalid"
    whatsapp_log = db_session.query(WhatsAppLog).filter_by(customer_id=customer.id).one()
    assert whatsapp_log.phone == customer.phone  # both now hold the same redacted placeholder


# --- C5: a completed export must be re-downloadable -------------------------


def test_completed_export_request_can_be_redownloaded(db_session):
    """A pentest pass found a lost/interrupted download (closed tab,
    dropped connection) after the *first* successful export had no way
    back — this 409'd on every retry once completed."""
    customer = _make_customer(db_session, phone="+919555500025")
    staff_id = _make_staff_id(db_session, phone="+919555599025")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)

    first, _ = compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    first_completed_at = first.completed_at

    second, second_data = compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    assert second.status == DataRequestStatus.COMPLETED
    assert second.completed_at == first_completed_at  # re-served, not re-completed
    assert second_data["profile"]["id"] == customer.id


def test_rejected_export_request_still_cannot_be_exported(db_session):
    customer = _make_customer(db_session, phone="+919555500026")
    staff_id = _make_staff_id(db_session, phone="+919555599026")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    compliance_service.reject_data_request(db_session, request.id, staff_id=staff_id, reason="Could not verify identity")
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 409


# --- C6: exports must include everything actually stored -------------------


def test_build_customer_export_includes_avatar_and_wishlist_notify_prefs(db_session):
    """A pentest pass found the export omitted two fields this customer
    had actually stored: their avatar, and their wishlist notify-on-
    restock/discount opt-ins."""
    customer = _make_customer(db_session, phone="+919555500027")
    customer.avatar_url = "https://cdn.example.com/avatar456.jpg"
    db_session.commit()
    variant = _seed_variant(db_session, slug="export-wishlist-item")
    db_session.add(Wishlist(customer_id=customer.id, variant_id=variant.id, notify_on_restock=True, notify_on_discount=True))
    db_session.commit()

    export_data = compliance_service.build_customer_export(db_session, customer.id)
    assert export_data["profile"]["avatar_url"] == customer.avatar_url
    assert export_data["wishlist"][0]["notify_on_restock"] is True
    assert export_data["wishlist"][0]["notify_on_discount"] is True
