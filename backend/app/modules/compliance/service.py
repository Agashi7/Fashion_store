"""Account Deletion & Data Export — Reconciled Spec Module 5.4.

Ref: Master Plan WP18.
"""
import json
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.audit.models import AuditLog
from app.modules.cart.models import Cart, CartItem
from app.modules.compliance.models import DataRequest, DataRequestStatus, DataRequestType
from app.modules.compliance.schemas import DataRequestOut
from app.modules.customers.models import Address, Customer, OTPVerification
from app.modules.notifications.models import EmailLog
from app.modules.orders import service as orders_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.payments.models import Payment, WebhookLog
from app.modules.returns.models import Return, ReturnStatus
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


def cancel_my_data_request(db: Session, request_id: str, *, customer_id: str) -> None:
    """A pentest pass found a customer had no way to withdraw a request
    they'd filed — a deletion request, once submitted, could only be
    acted on by staff (approve or reject), never taken back by the
    person who filed it. Only a still-PENDING request is cancellable;
    one already resolved has nothing left to cancel."""
    request = db.get(DataRequest, request_id)
    if request is None or request.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Data request not found")
    if request.status != DataRequestStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a pending request can be cancelled")
    db.delete(request)
    db.commit()


def get_my_completed_export(db: Session, request_id: str, *, customer_id: str) -> dict:
    """A pentest pass found the export flow only ever handed the file to
    the *staff member's* browser (`admin_export_data_request`'s own
    Content-Disposition download) — the customer whose data it was never
    actually received it; the owner was left to relay a file full of
    someone's personal data by hand. Once staff has approved and
    completed the request (proving intent/identity was checked), the
    customer can now pull the same export themselves, rebuilt fresh from
    current data rather than served from any stored copy (none is kept)."""
    request = db.get(DataRequest, request_id)
    if request is None or request.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Data request not found")
    if request.type != DataRequestType.EXPORT or request.status != DataRequestStatus.COMPLETED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This export is not ready to download yet")
    return build_customer_export(db, customer_id)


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
    profile, addresses, orders, returns, reviews, wallet ledger,
    wishlist, notification history, prior data requests, and cart.
    Deliberately excludes password_hash: a credential hash isn't "the
    customer's data" in the DPDP sense, it's security material with no
    legitimate reason to appear in an export.
    """
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")

    addresses = db.execute(select(Address).where(Address.customer_id == customer_id)).scalars().all()
    orders = db.execute(select(Order).where(Order.customer_id == customer_id)).scalars().all()
    order_ids = [o.id for o in orders]
    returns = (
        db.execute(select(Return).where(Return.order_id.in_(order_ids))).scalars().all() if order_ids else []
    )
    reviews = db.execute(select(Review).where(Review.customer_id == customer_id)).scalars().all()
    wallet_entries = db.execute(select(WalletLedger).where(WalletLedger.customer_id == customer_id)).scalars().all()
    wishlist_items = db.execute(select(Wishlist).where(Wishlist.customer_id == customer_id)).scalars().all()
    # A pentest pass found this omitted several things the customer had
    # actually stored: which email/WhatsApp sends reached them and at
    # what contact value, their own prior data requests, and their
    # current cart — all real personal data DPDP's "a copy of your data"
    # covers, not just the profile/order rows already here.
    email_logs = db.execute(select(EmailLog).where(EmailLog.customer_id == customer_id)).scalars().all()
    whatsapp_logs = db.execute(select(WhatsAppLog).where(WhatsAppLog.customer_id == customer_id)).scalars().all()
    prior_requests = db.execute(
        select(DataRequest).where(DataRequest.customer_id == customer_id).order_by(DataRequest.requested_at)
    ).scalars().all()
    cart = db.execute(select(Cart).where(Cart.customer_id == customer_id)).scalar_one_or_none()
    cart_items = (
        db.execute(select(CartItem).where(CartItem.cart_id == cart.id)).scalars().all() if cart is not None else []
    )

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
                # Shared with the order-detail API/PDF documents (TAX-3-
                # style reuse) — a pentest pass found this export's own
                # hand-rolled item list carried variant_id/quantity/price
                # only, never the product name a customer would actually
                # recognise their own order by.
                "items": orders_service.build_order_line_items(db, o),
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
        "notification_history": {
            "email": [
                {
                    "id": e.id, "to_email": e.to_email, "template_name": e.template_name,
                    "status": e.status.value, "order_id": e.order_id, "created_at": str(e.created_at),
                }
                for e in email_logs
            ],
            "whatsapp": [
                {
                    "id": w.id, "phone": w.phone, "template_name": w.template_name,
                    "status": w.status.value, "order_id": w.order_id, "created_at": str(w.created_at),
                }
                for w in whatsapp_logs
            ],
        },
        "data_requests": [
            {
                "id": r.id, "type": r.type.value, "status": r.status.value,
                "requested_at": str(r.requested_at), "completed_at": str(r.completed_at) if r.completed_at else None,
                "resolution_note": r.resolution_note,
            }
            for r in prior_requests
        ],
        "cart": [
            {"id": ci.id, "variant_id": ci.variant_id, "quantity": ci.quantity}
            for ci in cart_items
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

# A pentest pass found nothing stopped a deletion request from being
# approved while the account still had open business — an order still
# being shipped had its street address blanked mid-fulfillment, a
# pending return's refund would land in a wallet nobody could ever spend
# from again, and any wallet balance was simply discarded. These are the
# same "not actually done yet" states orders/service.py's own status
# machine and returns/service.py's own resolution flow already track —
# reused here rather than inventing a second notion of "in progress."
_OPEN_ORDER_STATUSES = (
    OrderStatus.PLACED, OrderStatus.CONFIRMED, OrderStatus.PACKED,
    OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY,
)
_OPEN_RETURN_STATUSES = (ReturnStatus.REQUESTED, ReturnStatus.APPROVED)


def _check_can_delete_customer(db: Session, customer: Customer) -> None:
    blockers: list[str] = []

    open_orders = db.scalar(
        select(func.count()).select_from(Order).where(
            Order.customer_id == customer.id, Order.status.in_(_OPEN_ORDER_STATUSES)
        )
    ) or 0
    if open_orders:
        blockers.append(f"{open_orders} order(s) still in progress")

    open_returns = db.scalar(
        select(func.count()).select_from(Return).join(Order, Return.order_id == Order.id).where(
            Order.customer_id == customer.id, Return.status.in_(_OPEN_RETURN_STATUSES)
        )
    ) or 0
    if open_returns:
        blockers.append(f"{open_returns} return(s) still pending")

    if customer.wallet_balance:
        blockers.append(f"a wallet balance of {customer.wallet_balance}")

    if blockers:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This account cannot be deleted yet: " + "; ".join(blockers) + ". Resolve these first.",
        )


def _redact_webhook_logs_for_customer(db: Session, customer_id: str) -> None:
    """A pentest pass found `WebhookLog.payload` — the raw Razorpay
    webhook body, stored verbatim for PAY-2's own replay-dedup — carries
    the payer's email/contact straight from Razorpay's own payload,
    completely independent of anything on the customer row. There's no
    direct customer_id/order_id column on this table to filter by (it
    predates any order match succeeding — see payments/service.py's own
    handle_webhook_event), so this locates a customer's own webhook logs
    the same way that function does: by the razorpay_order_id/
    razorpay_payment_id on their Payment rows, then redacts just the
    email/contact fields in place. The row itself (and its payload_hash,
    untouched) stays — a legitimate delivery/replay record, same
    "retain but scrub" reasoning as every other log this function
    touches."""
    order_ids = [row[0] for row in db.execute(select(Order.id).where(Order.customer_id == customer_id)).all()]
    if not order_ids:
        return
    razorpay_ids: set[str] = set()
    for razorpay_order_id, razorpay_payment_id in db.execute(
        select(Payment.razorpay_order_id, Payment.razorpay_payment_id).where(Payment.order_id.in_(order_ids))
    ).all():
        if razorpay_order_id:
            razorpay_ids.add(razorpay_order_id)
        if razorpay_payment_id:
            razorpay_ids.add(razorpay_payment_id)
    if not razorpay_ids:
        return

    logs = db.execute(
        select(WebhookLog).where(or_(*(WebhookLog.payload.like(f"%{rid}%") for rid in razorpay_ids)))
    ).scalars().all()
    for log in logs:
        try:
            data = json.loads(log.payload)
        except (ValueError, TypeError):
            continue
        entity = data.get("payload", {}).get("payment", {}).get("entity", {})
        changed = False
        if entity.get("email"):
            entity["email"] = None
            changed = True
        if entity.get("contact"):
            entity["contact"] = None
            changed = True
        if changed:
            log.payload = json.dumps(data)


def _set_audit_redaction_scope(db: Session) -> None:
    """audit_log has a Postgres trigger blocking UPDATE/DELETE outright
    (migration a1c4e9f27d3b) — deliberately, so nothing can quietly
    rewrite the trail. A DPDP deletion is the one legitimate exception:
    it has to be able to scrub a customer's own PII back out of a row
    that recorded it (see _redact_manual_order_audit_logs_for_customer).
    `SET LOCAL` scopes the trigger's escape hatch to this transaction
    only — it's gone the moment this commits or rolls back, so no other
    code path can piggyback on it. A no-op under SQLite (the test
    database), which has no such trigger to bypass."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL app.audit_redaction = 'true'"))


def _redact_manual_order_audit_logs_for_customer(db: Session, customer_id: str) -> None:
    """A pentest pass found `order.create_manual`'s own audit row
    (orders/router.py::admin_create_manual_order) stores the customer's
    phone number in `after_value_json`, completely independent of the
    customer row — the same class of leak as `Order.guest_phone`, just
    in the audit trail instead of the order itself. Only the
    `customer_phone` key is touched; every other field this action ever
    recorded (delivery_method, ...) is left exactly as it was."""
    order_ids = [row[0] for row in db.execute(select(Order.id).where(Order.customer_id == customer_id)).all()]
    if not order_ids:
        return
    rows = db.execute(
        select(AuditLog).where(
            AuditLog.entity_type == "order",
            AuditLog.action == "order.create_manual",
            AuditLog.entity_id.in_(order_ids),
        )
    ).scalars().all()
    if not rows:
        return

    _set_audit_redaction_scope(db)
    for row in rows:
        if not row.after_value_json:
            continue
        try:
            data = json.loads(row.after_value_json)
        except (ValueError, TypeError):
            continue
        if data.get("customer_phone"):
            data["customer_phone"] = None
            row.after_value_json = json.dumps(data)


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
    # phone is unique + NOT NULL (String(20)) and the key several other
    # tables (OTPVerification, guest orders) still hold the *original*
    # value under — capture it before it's overwritten below.
    original_phone = customer.phone

    customer.name = None
    customer.email = None
    # can't null phone, so replace it with a synthetic, still-unique-
    # enough placeholder that is no longer real PII. The full 36-char
    # customer.id doesn't fit in String(20) — "deleted-" + the full id
    # overflowed the column on a real Postgres run (SQLite doesn't
    # enforce VARCHAR length, so this only surfaced there, not in the
    # test suite); 8 hex chars is well within budget and, derived from
    # an already-unique id, collision odds are negligible at this
    # store's scale.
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

    # The database audit-redaction guard verifies this inactive state in the
    # same transaction. SessionLocal disables autoflush, so make it visible
    # before any audit row is redacted; this does not commit the deletion.
    db.flush([customer])

    db.execute(
        update(EmailLog).where(EmailLog.customer_id == customer.id).values(to_email=f"{redacted}@redacted.invalid")
    )
    db.execute(update(WhatsAppLog).where(WhatsAppLog.customer_id == customer.id).values(phone=redacted))
    # A pentest pass found the redaction above misses every OTP-send log
    # entirely: customers/router.py::otp_request never passes a
    # customer_id to send_whatsapp_template (none may exist yet at
    # first-ever request, and even for a returning login the call site
    # never looks one up), so every login OTP's own WhatsAppLog row has
    # customer_id NULL and carries the real phone number with nothing
    # above ever reaching it. Matches on the phone value itself instead —
    # reliable going forward now that otp_request always normalizes
    # before sending/logging (see that fix's own comment); a pre-fix row
    # holding a raw, non-canonical variant of the number predates that
    # guarantee and isn't retroactively caught here.
    db.execute(
        update(WhatsAppLog).where(WhatsAppLog.customer_id.is_(None), WhatsAppLog.phone == original_phone).values(phone=redacted)
    )
    _redact_webhook_logs_for_customer(db, customer.id)
    _redact_manual_order_audit_logs_for_customer(db, customer.id)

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

    # A pentest pass found a deleted guest's real phone number kept
    # showing up everywhere an order was displayed: `Order.guest_phone`
    # snapshots it independently of the customer row (see checkout's own
    # `place_order`), and `get_customer_display_name` falls back to it
    # the instant `customer.name` goes blank — the admin order list,
    # invoices, and reporting exports all kept printing it after
    # "deletion." Every order this customer placed is already tied to
    # them via customer_id, so the display name helper has no need for
    # this snapshot any more once the customer row itself is anonymised.
    db.execute(update(Order).where(Order.customer_id == customer.id).values(guest_phone=None))

    # A pentest pass found this had no legitimate reason to be kept once
    # the account is gone — unlike EmailLog/WhatsAppLog, an OTP row is
    # not a send-audit record anyone would ever need to reconcile
    # against, it's just a short-lived login artifact carrying the real
    # phone number in the clear.
    db.execute(delete(OTPVerification).where(OTPVerification.phone == original_phone))

    # A pentest pass found a customer's published review photos and
    # return photos survived deletion untouched — real personal photos,
    # not metadata. The review/return records themselves (rating, text,
    # reason, status) stay, same "retain but scrub" reasoning as
    # everything else here; reviews already display as "Verified Buyer"
    # regardless (reviews/service.py::_customer_display_name), so this is
    # about the photo content itself, not attribution.
    db.execute(update(Review).where(Review.customer_id == customer.id).values(photo_url=None))
    db.execute(
        update(Return)
        .where(Return.order_id.in_(select(Order.id).where(Order.customer_id == customer.id)))
        .values(photo_url=None)
    )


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
    # A pentest pass found nothing checked for open business before
    # anonymising an account — see _check_can_delete_customer's own
    # comment for what that let through.
    _check_can_delete_customer(db, customer)
    anonymize_customer(db, customer)

    request.status = DataRequestStatus.COMPLETED
    request.completed_at = utcnow()
    request.handled_by_staff_id = staff_id
    db.flush()
    return request
