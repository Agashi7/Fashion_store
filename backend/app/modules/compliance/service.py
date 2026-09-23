"""Account Deletion & Data Export — Reconciled Spec Module 5.4.

Ref: Master Plan WP18.
"""
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.compliance.models import DataRequest, DataRequestStatus, DataRequestType
from app.modules.compliance.schemas import DataRequestOut
from app.modules.customers.models import Address, Customer
from app.modules.notifications.models import EmailLog
from app.modules.orders.models import Order, OrderItem
from app.modules.returns.models import Return
from app.modules.reviews.models import Review
from app.modules.wallet.models import WalletLedger
from app.modules.whatsapp.models import WhatsAppLog
from app.modules.wishlist.models import Wishlist

# Open Question #9, resolved in the Master Plan's own Open Questions
# table: "DPDP request SLA (days) ... 30 days, enforced in-workflow."
SLA_DAYS = 30


def _due_at(request: DataRequest):
    return request.requested_at + timedelta(days=SLA_DAYS)


def _is_overdue(request: DataRequest) -> bool:
    return request.status == DataRequestStatus.PENDING and utcnow() > _due_at(request)


def data_request_out(request: DataRequest) -> DataRequestOut:
    return DataRequestOut(
        id=request.id, customer_id=request.customer_id, type=request.type, status=request.status,
        requested_at=request.requested_at, due_at=_due_at(request), is_overdue=_is_overdue(request),
        completed_at=request.completed_at, handled_by_staff_id=request.handled_by_staff_id,
        resolution_note=request.resolution_note,
    )


def create_data_request(db: Session, *, customer_id: str, request_type: DataRequestType) -> DataRequest:
    existing = db.execute(
        select(DataRequest).where(
            DataRequest.customer_id == customer_id, DataRequest.type == request_type,
            DataRequest.status == DataRequestStatus.PENDING,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"You already have a pending {request_type.value} request"
        )
    request = DataRequest(customer_id=customer_id, type=request_type)
    try:
        # The check above is still the fast, common-case path — this
        # SAVEPOINT only matters for the race it can't close on its own
        # (two submissions racing the same "any pending request of this
        # type?" check, both passing it, both inserting). A pentest pass
        # found this crashed a *third* submission outright, since nothing
        # in the admin queue expected more than one pending row per
        # (customer, type). Same pattern as
        # staff/service.py::create_staff's own insert race.
        with db.begin_nested():
            db.add(request)
            db.flush()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"You already have a pending {request_type.value} request"
        ) from None
    db.commit()
    db.refresh(request)
    return request


def list_my_data_requests(db: Session, customer_id: str) -> list[DataRequest]:
    stmt = (
        select(DataRequest)
        .where(DataRequest.customer_id == customer_id)
        .order_by(DataRequest.requested_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def list_data_requests_admin(db: Session, *, status_filter: DataRequestStatus | None = None) -> list[DataRequest]:
    stmt = select(DataRequest).order_by(DataRequest.requested_at.desc())
    if status_filter is not None:
        stmt = stmt.where(DataRequest.status == status_filter)
    return list(db.execute(stmt).scalars().all())


def _get_data_request_for_update(db: Session, request_id: str) -> DataRequest:
    """Row-locked variant for the three functions below that actually
    resolve a request (reject / export / anonymize) — a pentest pass
    found two concurrent owner actions on the same request (a reject and
    an anonymize double-clicked, or fired from two tabs) could both pass
    the "still pending?" check and both act: proved live, a request left
    the account anonymised while its own status still read "Rejected".
    Same `with_for_update()` + `execution_options(populate_existing=True)`
    pattern wallet/service.py::post_wallet_entry uses (the second part
    matters here too, for the same reason: nothing pre-loads this row
    unlocked before these callers run today, but a future caller that
    does would otherwise silently reintroduce the exact race this
    closes). The second call to reach here blocks until the first
    commits, then re-reads the real (already-resolved) status and 409s."""
    request = db.execute(
        select(DataRequest)
        .where(DataRequest.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Data request not found")
    return request


def reject_data_request(db: Session, request_id: str, *, staff_id: str, reason: str) -> DataRequest:
    """Does not commit — the caller (compliance/router.py) pairs this with
    its own audit_log row (RBAC-3 pattern)."""
    request = _get_data_request_for_update(db, request_id)
    if request.status != DataRequestStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request has already been {request.status.value}")
    request.status = DataRequestStatus.REJECTED
    request.resolution_note = reason
    request.completed_at = utcnow()
    request.handled_by_staff_id = staff_id
    db.flush()
    return request


# --- Export (Module 5.4, export path) ---------------------------------------


def build_customer_export(db: Session, customer_id: str) -> dict:
    """Assembles the customer's own data as a JSON-serialisable dict —
    profile, addresses, orders, returns, reviews, wallet ledger, and
    wishlist. Deliberately excludes password_hash: a credential hash
    isn't "the customer's data" in the DPDP sense, it's security
    material with no legitimate reason to appear in an export.
    """
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")

    addresses = db.execute(select(Address).where(Address.customer_id == customer_id)).scalars().all()
    orders = db.execute(select(Order).where(Order.customer_id == customer_id)).scalars().all()
    order_ids = [o.id for o in orders]
    order_items = (
        db.execute(select(OrderItem).where(OrderItem.order_id.in_(order_ids))).scalars().all() if order_ids else []
    )
    returns = (
        db.execute(select(Return).where(Return.order_id.in_(order_ids))).scalars().all() if order_ids else []
    )
    reviews = db.execute(select(Review).where(Review.customer_id == customer_id)).scalars().all()
    wallet_entries = db.execute(select(WalletLedger).where(WalletLedger.customer_id == customer_id)).scalars().all()
    wishlist_items = db.execute(select(Wishlist).where(Wishlist.customer_id == customer_id)).scalars().all()

    return {
        "profile": {
            "id": customer.id, "name": customer.name, "phone": customer.phone, "email": customer.email,
            "is_guest": customer.is_guest, "is_verified": customer.is_verified,
            "preferred_language": customer.preferred_language, "marketing_consent": customer.marketing_consent,
            "consent_updated_at": str(customer.consent_updated_at) if customer.consent_updated_at else None,
            "wallet_balance": float(customer.wallet_balance), "created_at": str(customer.created_at),
            # A pentest pass found the export omitted two fields this
            # customer had actually stored: their avatar and, per
            # wishlist item below, their notify-on-restock/discount
            # opt-ins — both real personal data DPDP's "a copy of your
            # data" covers, not just the profile/order rows already here.
            "avatar_url": customer.avatar_url,
        },
        "addresses": [
            {
                "id": a.id, "label": a.label, "line1": a.line1, "line2": a.line2, "landmark": a.landmark,
                "city": a.city, "state": a.state, "pincode": a.pincode, "is_default": a.is_default,
            }
            for a in addresses
        ],
        "orders": [
            {
                "id": o.id, "status": o.status.value, "subtotal": float(o.subtotal), "discount": float(o.discount),
                "total": float(o.total), "coupon_code": o.coupon_code, "source": o.source.value,
                "created_at": str(o.created_at),
                "items": [
                    {"variant_id": i.variant_id, "quantity": i.quantity, "price_at_purchase": float(i.price_at_purchase)}
                    for i in order_items if i.order_id == o.id
                ],
            }
            for o in orders
        ],
        "returns": [
            {
                "id": r.id, "order_id": r.order_id, "reason": r.reason.value, "status": r.status.value,
                "refund_type": r.refund_type.value if r.refund_type else None, "requested_at": str(r.requested_at),
            }
            for r in returns
        ],
        "reviews": [
            {
                "id": rv.id, "product_id": rv.product_id, "rating": rv.rating, "review_text": rv.review_text,
                "fit_feedback": rv.fit_feedback.value if rv.fit_feedback else None, "status": rv.status.value,
                "created_at": str(rv.created_at),
            }
            for rv in reviews
        ],
        "wallet_ledger": [
            {
                "id": w.id, "type": w.type.value, "amount": float(w.amount), "reason": w.reason,
                "created_at": str(w.created_at),
            }
            for w in wallet_entries
        ],
        "wishlist": [
            {
                "id": w.id, "variant_id": w.variant_id, "notify_on_restock": w.notify_on_restock,
                "notify_on_discount": w.notify_on_discount, "created_at": str(w.created_at),
            }
            for w in wishlist_items
        ],
    }


def complete_export_request(db: Session, request_id: str, *, staff_id: str) -> tuple[DataRequest, dict]:
    """Does not commit — the caller (compliance/router.py) pairs this with
    its own audit_log row (RBAC-3 pattern)."""
    request = _get_data_request_for_update(db, request_id)
    if request.type != DataRequestType.EXPORT:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This is not an export request")
    if request.status == DataRequestStatus.REJECTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This request has already been rejected")

    if request.status == DataRequestStatus.COMPLETED:
        # A pentest pass found a lost/interrupted download (closed tab,
        # dropped connection) after the *first* successful export had no
        # way back — this endpoint 409'd on every retry, since it only
        # ever recognised PENDING as "still my job to do." Re-download is
        # not a new completion: rebuild the same customer's export fresh
        # (current data, not a stale cache) and hand it back again
        # without re-running the completed_at/handled_by_staff_id
        # transition a second time.
        return request, build_customer_export(db, request.customer_id)

    export_data = build_customer_export(db, request.customer_id)
    request.status = DataRequestStatus.COMPLETED
    request.completed_at = utcnow()
    request.handled_by_staff_id = staff_id
    db.flush()
    return request, export_data


# --- Deletion / anonymisation (Module 5.4, deletion path) -------------------


def anonymize_customer(db: Session, customer: Customer) -> None:
    """Orders, payments, returns, reviews, and wallet_ledger all
    reference customer_id and are retained for GST/accounting and audit
    reasons — hard-deleting the customer row would either cascade-break
    that financial history or leave dangling references, and outright
    isn't what "deletion" means for a compliant e-commerce ledger
    anyway. So a deletion request anonymises personally-identifying
    fields on the customer row instead of deleting it, and removes
    addresses that aren't tied to a retained order outright (pure PII
    with no financial record-keeping reason to retain).
    """
    customer.name = None
    customer.email = None
    # phone is unique + NOT NULL (String(20)) — can't null it, so replace
    # it with a synthetic, still-unique-enough placeholder that is no
    # longer real PII. The full 36-char customer.id doesn't fit in
    # String(20) — "deleted-" + the full id overflowed the column on a
    # real Postgres run (SQLite doesn't enforce VARCHAR length, so this
    # only surfaced there, not in the test suite); 8 hex chars is well
    # within budget and, derived from an already-unique id, collision
    # odds are negligible at this store's scale.
    redacted = f"deleted-{customer.id[:8]}"
    customer.phone = redacted
    customer.password_hash = None
    # A pentest pass found this left two other identifying things
    # behind: the account's avatar photo (real personal data, not
    # metadata) and, in notifications/whatsapp's own send logs, the
    # *original* email/phone this customer was reached at — those logs
    # snapshot their own contact info independently of the customer row
    # (see EmailLog.to_email/WhatsAppLog.phone's own module docstrings),
    # so anonymising the customer row alone left a full paper trail of
    # who this account used to be. The log rows themselves are kept
    # (a legitimate send-audit record, same "retain but scrub" reasoning
    # as orders/returns/reviews above) — only the identifying contact
    # value on each is redacted.
    customer.avatar_url = None
    customer.is_active = False
    customer.marketing_consent = False
    customer.consent_updated_at = utcnow()

    db.execute(
        update(EmailLog).where(EmailLog.customer_id == customer.id).values(to_email=f"{redacted}@redacted.invalid")
    )
    db.execute(update(WhatsAppLog).where(WhatsAppLog.customer_id == customer.id).values(phone=redacted))

    # A pentest pass found this unconditionally deleted every address,
    # including ones an order's own address_id (NOT NULL, no cascade)
    # still points to — the DELETE hit that foreign key and raw-500'd,
    # leaving the whole request stuck PENDING and the account still
    # active. An order's shipping address is part of that order's own
    # retained record (same "financial history stays" reasoning as the
    # order row itself), so it can't be deleted — redact its identifying
    # free-text fields in place instead, matching how the customer row
    # itself is handled. city/state/pincode are left as-is: coarse
    # geography needed for the retained order's own tax/GST jurisdiction,
    # not PII on their own the way a full street address is.
    referenced_address_ids = {
        row[0] for row in db.execute(select(Order.address_id).where(Order.customer_id == customer.id)).all()
    }
    for address in db.execute(select(Address).where(Address.customer_id == customer.id)).scalars().all():
        if address.id in referenced_address_ids:
            address.label = "Redacted"
            address.line1 = "Redacted"
            address.line2 = None
            address.landmark = None
            address.is_default = False
        else:
            db.delete(address)


def complete_deletion_request(db: Session, request_id: str, *, staff_id: str) -> DataRequest:
    """Does not commit — the caller (compliance/router.py) pairs this with
    its own audit_log row (RBAC-3 pattern)."""
    request = _get_data_request_for_update(db, request_id)
    if request.status != DataRequestStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request has already been {request.status.value}")
    if request.type != DataRequestType.DELETION:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This is not a deletion request")

    customer = db.get(Customer, request.customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")
    anonymize_customer(db, customer)

    request.status = DataRequestStatus.COMPLETED
    request.completed_at = utcnow()
    request.handled_by_staff_id = staff_id
    db.flush()
    return request
