"""Compliance — Master Plan WP18: data_requests workflow (Module 5.4),
30-day SLA (Open Question #9).
"""
import hashlib
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.core.security import hash_password
from app.core.time import utcnow
from app.modules.cart.models import Cart, CartItem
from app.modules.compliance import service as compliance_service
from app.modules.compliance.models import DataRequest, DataRequestStatus, DataRequestType
from app.modules.customers.models import Address, Customer, OTPVerification
from app.modules.notifications.models import EmailLog
from app.modules.orders.models import Order, OrderItem, OrderStatus
from app.modules.payments.models import Payment, PaymentType, WebhookLog
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.returns.models import Return, ReturnReason, ReturnStatus
from app.modules.reviews.models import Review, ReviewStatus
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
    # DELIVERED (a final status) — this test is about address redaction
    # (C1), not the open-business gate this round's own pentest pass
    # added; an order not yet DELIVERED would now correctly block
    # deletion outright (see test_complete_deletion_request_blocks_when_
    # an_order_is_still_open below).
    db_session.add(Order(
        customer_id=customer.id, address_id=address.id, subtotal=1000, total=1050, tax_type="intra_state",
        status=OrderStatus.DELIVERED,
    ))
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


def _seed_delivered_order(db_session, customer, *, slug="order-item", status=OrderStatus.DELIVERED):
    """An order + order_item + address, wired the way a real placed
    order is — reused by several of the findings below that need a real
    order to hang a return/review/webhook off of."""
    variant = _seed_variant(db_session, slug=slug)
    address = Address(customer_id=customer.id, line1="1 Main St", city="Kovilpatti", state="Tamil Nadu", pincode="628501")
    db_session.add(address)
    db_session.flush()
    order = Order(
        customer_id=customer.id, address_id=address.id, subtotal=500, total=525, tax_type="intra_state",
        status=status,
    )
    db_session.add(order)
    db_session.flush()
    item = OrderItem(order_id=order.id, variant_id=variant.id, quantity=1, price_at_purchase=500)
    db_session.add(item)
    db_session.commit()
    db_session.refresh(order)
    db_session.refresh(item)
    return order, item, variant


# --- New pentest pass, round 2: open-business gate before deletion ---------


def test_complete_deletion_request_blocks_when_an_order_is_still_open(db_session):
    """A pentest pass found nothing stopped a deletion request from being
    approved while an order was still mid-fulfillment — its shipping
    address got blanked out from under it."""
    customer = _make_customer(db_session, phone="+919555500030")
    _seed_delivered_order(db_session, customer, slug="open-order-item", status=OrderStatus.SHIPPED)
    staff_id = _make_staff_id(db_session, phone="+919555599030")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 409
    assert "order" in exc_info.value.detail.lower()

    db_session.refresh(customer)
    assert customer.name is not None  # untouched — anonymize never ran


def test_complete_deletion_request_blocks_when_a_return_is_still_pending(db_session):
    """A pentest pass found a pending return's eventual refund could
    land in a wallet on an account nobody could ever log into again."""
    customer = _make_customer(db_session, phone="+919555500031")
    order, item, _ = _seed_delivered_order(db_session, customer, slug="pending-return-item")
    db_session.add(Return(order_id=order.id, order_item_id=item.id, reason=ReturnReason.DAMAGED, status=ReturnStatus.REQUESTED))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599031")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 409
    assert "return" in exc_info.value.detail.lower()


def test_complete_deletion_request_blocks_when_wallet_balance_nonzero(db_session):
    """A pentest pass found a wallet balance was simply discarded on
    deletion, with nothing prompting a refund or a warning first."""
    customer = _make_customer(db_session, phone="+919555500032")
    staff_id = _make_staff_id(db_session, phone="+919555599032")
    wallet_service.post_wallet_entry(
        db_session, customer_id=customer.id, entry_type=WalletTransactionType.CREDIT,
        amount=Decimal("250"), reason="Goodwill", staff_id=staff_id,
    )
    db_session.commit()
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    assert exc_info.value.status_code == 409
    assert "wallet" in exc_info.value.detail.lower()


def test_complete_deletion_request_allowed_once_order_delivered_and_wallet_zero(db_session):
    """The gate only blocks genuinely open business — a DELIVERED order
    with no wallet balance and no open return still deletes cleanly."""
    customer = _make_customer(db_session, phone="+919555500033")
    _seed_delivered_order(db_session, customer, slug="closed-order-item", status=OrderStatus.DELIVERED)
    staff_id = _make_staff_id(db_session, phone="+919555599033")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    updated = compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    assert updated.status == DataRequestStatus.COMPLETED


# --- New pentest pass, round 2: guest_phone survives anonymization ---------


def test_anonymize_clears_guest_phone_on_orders(db_session):
    """A pentest pass found a deleted guest's real phone number kept
    showing up in the admin order list, invoices, and reporting exports
    — Order.guest_phone snapshots it independently of the customer row,
    and get_customer_display_name falls back to it the instant
    customer.name goes blank."""
    customer = _make_customer(db_session, phone="+919555500034")
    order, _, _ = _seed_delivered_order(db_session, customer, slug="guest-phone-item")
    order.guest_phone = customer.phone
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599034")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    db_session.refresh(order)

    assert order.guest_phone is None


# --- New pentest pass, round 2: webhook logs keep the payer's contact info -


def test_anonymize_redacts_email_and_contact_in_matching_webhook_logs(db_session):
    """A pentest pass found WebhookLog.payload — the raw Razorpay
    webhook body, kept for PAY-2's own replay-dedup — carries the
    payer's email/contact straight from Razorpay, untouched by
    anonymization since there's no customer_id column on this table at
    all."""
    customer = _make_customer(db_session, phone="+919555500035")
    order, _, _ = _seed_delivered_order(db_session, customer, slug="webhook-item")
    payment = Payment(
        order_id=order.id, razorpay_order_id="order_LiveVerifyABC123", razorpay_payment_id="pay_LiveVerifyXYZ789",
        payment_type=PaymentType.PREPAID_FULL, amount=525,
    )
    db_session.add(payment)
    payload = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {
            "id": "pay_LiveVerifyXYZ789", "order_id": "order_LiveVerifyABC123",
            "email": customer.email, "contact": customer.phone,
        }}},
    }
    raw = json.dumps(payload).encode()
    db_session.add(WebhookLog(
        source="razorpay", event_type="payment.captured",
        payload_hash=hashlib.sha256(raw).hexdigest(), payload=raw.decode(), processed=True,
    ))
    # An unrelated webhook log (a different order's payment) must be
    # left completely alone.
    other_payload = {"payload": {"payment": {"entity": {"id": "pay_Unrelated999", "email": "someone-else@example.com", "contact": "+919000000000"}}}}
    other_raw = json.dumps(other_payload).encode()
    db_session.add(WebhookLog(
        source="razorpay", event_type="payment.captured",
        payload_hash=hashlib.sha256(other_raw).hexdigest(), payload=other_raw.decode(), processed=True,
    ))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599035")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    matching_log = db_session.query(WebhookLog).filter_by(payload_hash=hashlib.sha256(raw).hexdigest()).one()
    matching_data = json.loads(matching_log.payload)
    entity = matching_data["payload"]["payment"]["entity"]
    assert entity["email"] is None
    assert entity["contact"] is None
    assert entity["id"] == "pay_LiveVerifyXYZ789"  # non-identifying fields untouched

    unrelated_log = db_session.query(WebhookLog).filter_by(payload_hash=hashlib.sha256(other_raw).hexdigest()).one()
    unrelated_data = json.loads(unrelated_log.payload)
    assert unrelated_data["payload"]["payment"]["entity"]["email"] == "someone-else@example.com"


# --- New pentest pass, round 2: OTP records keep the real phone ------------


def test_anonymize_deletes_otp_verification_rows_for_the_original_phone(db_session):
    customer = _make_customer(db_session, phone="+919555500036")
    db_session.add(OTPVerification(phone=customer.phone, otp_hash="x", expires_at=utcnow() + timedelta(minutes=5)))
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599036")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)
    original_phone = customer.phone

    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    assert db_session.query(OTPVerification).filter_by(phone=original_phone).count() == 0


# --- New pentest pass, round 2: review/return photos survive deletion ------


def test_anonymize_clears_review_and_return_photo_urls(db_session):
    """A pentest pass found a customer's published review photos and
    return photos survived deletion untouched — the review/return
    records themselves (rating, text, reason, status) are legitimately
    retained, but the photo content is not."""
    customer = _make_customer(db_session, phone="+919555500037")
    order, item, variant = _seed_delivered_order(db_session, customer, slug="photo-item")
    review = Review(
        order_item_id=item.id, customer_id=customer.id, product_id=variant.product_id, rating=5,
        review_text="Great fit", photo_url="https://cdn.example.com/review123.jpg", status=ReviewStatus.APPROVED,
    )
    db_session.add(review)
    ret = Return(
        order_id=order.id, order_item_id=item.id, reason=ReturnReason.DAMAGED,
        photo_url="https://cdn.example.com/return456.jpg", status=ReturnStatus.REJECTED,
    )
    db_session.add(ret)
    db_session.commit()
    staff_id = _make_staff_id(db_session, phone="+919555599037")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()
    db_session.refresh(review)
    db_session.refresh(ret)

    assert review.photo_url is None
    assert review.review_text == "Great fit"  # the record itself is retained
    assert ret.photo_url is None
    assert ret.reason == ReturnReason.DAMAGED  # the record itself is retained


# --- New pentest pass, round 2: export omissions ----------------------------


def test_build_customer_export_includes_notification_history_prior_requests_and_cart(db_session):
    customer = _make_customer(db_session, phone="+919555500038")
    db_session.add(EmailLog(customer_id=customer.id, to_email=customer.email, template_name="order_confirmation"))
    db_session.add(WhatsAppLog(customer_id=customer.id, phone=customer.phone, template_name="order_confirmation"))
    variant = _seed_variant(db_session, slug="cart-export-item")
    cart = Cart(customer_id=customer.id)
    db_session.add(cart)
    db_session.flush()
    db_session.add(CartItem(cart_id=cart.id, variant_id=variant.id, quantity=2))
    db_session.commit()
    compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)

    export_data = compliance_service.build_customer_export(db_session, customer.id)

    assert len(export_data["notification_history"]["email"]) == 1
    assert export_data["notification_history"]["email"][0]["to_email"] == customer.email
    assert len(export_data["notification_history"]["whatsapp"]) == 1
    assert len(export_data["data_requests"]) == 1
    assert export_data["data_requests"][0]["type"] == "export"
    assert len(export_data["cart"]) == 1
    assert export_data["cart"][0]["quantity"] == 2


def test_build_customer_export_order_items_include_product_name(db_session):
    """A pentest pass found the export's own hand-rolled order-item list
    carried variant_id/quantity/price only, never the product name a
    customer would actually recognise their own order by."""
    customer = _make_customer(db_session, phone="+919555500039")
    _seed_delivered_order(db_session, customer, slug="export-name-item")

    export_data = compliance_service.build_customer_export(db_session, customer.id)
    item = export_data["orders"][0]["items"][0]
    assert item["product_name"] == "Item"
    assert item["size"] == "M"
    assert item["color"] == "Blue"


# --- New pentest pass, round 2: the customer never received their export --


def test_get_my_completed_export_requires_completed_status(db_session):
    customer = _make_customer(db_session, phone="+919555500040")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.get_my_completed_export(db_session, request.id, customer_id=customer.id)
    assert exc_info.value.status_code == 409


def test_get_my_completed_export_rejects_a_different_customers_request(db_session):
    owner_customer = _make_customer(db_session, phone="+919555500041")
    other_customer = _make_customer(db_session, phone="+919555500042")
    staff_id = _make_staff_id(db_session, phone="+919555599041")
    request = compliance_service.create_data_request(db_session, customer_id=owner_customer.id, request_type=DataRequestType.EXPORT)
    compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.get_my_completed_export(db_session, request.id, customer_id=other_customer.id)
    assert exc_info.value.status_code == 404


def test_get_my_completed_export_returns_the_real_export_once_completed(db_session):
    customer = _make_customer(db_session, phone="+919555500043")
    staff_id = _make_staff_id(db_session, phone="+919555599043")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    compliance_service.complete_export_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    export_data = compliance_service.get_my_completed_export(db_session, request.id, customer_id=customer.id)
    assert export_data["profile"]["id"] == customer.id


# --- New pentest pass, round 2: a customer can cancel their own pending ----
# --- request -----------------------------------------------------------


def test_cancel_my_data_request_removes_a_pending_request(db_session):
    customer = _make_customer(db_session, phone="+919555500044")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)

    compliance_service.cancel_my_data_request(db_session, request.id, customer_id=customer.id)

    assert db_session.get(DataRequest, request.id) is None
    # And filing a new one of the same type is allowed again — no
    # leftover "pending" row blocking it.
    compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)


def test_cancel_my_data_request_rejects_an_already_resolved_request(db_session):
    customer = _make_customer(db_session, phone="+919555500045")
    staff_id = _make_staff_id(db_session, phone="+919555599045")
    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.EXPORT)
    compliance_service.reject_data_request(db_session, request.id, staff_id=staff_id, reason="x")
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.cancel_my_data_request(db_session, request.id, customer_id=customer.id)
    assert exc_info.value.status_code == 409


def test_cancel_my_data_request_rejects_a_different_customers_request(db_session):
    owner_customer = _make_customer(db_session, phone="+919555500046")
    other_customer = _make_customer(db_session, phone="+919555500047")
    request = compliance_service.create_data_request(db_session, customer_id=owner_customer.id, request_type=DataRequestType.EXPORT)

    with pytest.raises(HTTPException) as exc_info:
        compliance_service.cancel_my_data_request(db_session, request.id, customer_id=other_customer.id)
    assert exc_info.value.status_code == 404
    assert db_session.get(DataRequest, request.id) is not None  # untouched


# --- Audit module pentest, round 2: a deleted customer's manual-order ------
# --- audit row kept their real phone -----------------------------------


def test_anonymize_redacts_customer_phone_from_manual_order_audit_log(db_session):
    """A pentest pass found `order.create_manual`'s own audit row stores
    the customer's phone in `after_value_json`, completely independent
    of the customer row — the same class of leak as Order.guest_phone,
    just in the audit trail instead of the order itself."""
    from app.modules.audit.models import AuditLog

    customer = _make_customer(db_session, phone="+919555500048")
    order, _, _ = _seed_delivered_order(db_session, customer, slug="manual-order-audit-item")
    staff_id = _make_staff_id(db_session, phone="+919555599048")
    db_session.add(AuditLog(
        staff_id=staff_id, action="order.create_manual", entity_type="order", entity_id=order.id,
        after_value_json='{"customer_phone": "+919555500048", "delivery_method": "cod"}',
    ))
    db_session.commit()

    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)
    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    row = db_session.query(AuditLog).filter_by(entity_type="order", action="order.create_manual", entity_id=order.id).one()
    assert "+919555500048" not in row.after_value_json
    assert '"delivery_method": "cod"' in row.after_value_json  # untouched — only the phone is redacted


def test_anonymize_leaves_unrelated_manual_order_audit_logs_alone(db_session):
    """A different customer's own manual-order audit row must never be
    touched by someone else's deletion."""
    from app.modules.audit.models import AuditLog

    customer = _make_customer(db_session, phone="+919555500049")
    other_customer = _make_customer(db_session, phone="+919555500050")
    order, _, _ = _seed_delivered_order(db_session, customer, slug="manual-order-audit-item-2")
    other_order, _, _ = _seed_delivered_order(db_session, other_customer, slug="manual-order-audit-item-3")
    staff_id = _make_staff_id(db_session, phone="+919555599049")
    db_session.add(AuditLog(
        staff_id=staff_id, action="order.create_manual", entity_type="order", entity_id=other_order.id,
        after_value_json='{"customer_phone": "+919555500050", "delivery_method": "cod"}',
    ))
    db_session.commit()

    request = compliance_service.create_data_request(db_session, customer_id=customer.id, request_type=DataRequestType.DELETION)
    compliance_service.complete_deletion_request(db_session, request.id, staff_id=staff_id)
    db_session.commit()

    other_row = db_session.query(AuditLog).filter_by(entity_type="order", action="order.create_manual", entity_id=other_order.id).one()
    assert "+919555500050" in other_row.after_value_json
