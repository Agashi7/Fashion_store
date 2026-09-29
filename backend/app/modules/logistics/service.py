"""COD reconciliation — Reconciled Spec Module 10.5.

Ref: Master Plan WP11. Business rules follow the existing COD- prefix
(COD-1/COD-2/COD-3 are the checkout-time eligibility rules in
orders/service.py and settings/service.py):

    COD-4 — a remittance can only move to "remitted" once it has first
    been marked "collected"; cash can't be handed back that was never
    recorded as taken.
    COD-5 — an amount that doesn't match what's actually owed is
    flagged as a discrepancy rather than silently accepted as settled,
    so the owner can chase the gap with the courier instead of it
    disappearing into a "collected"/"remitted" status that overstates
    reality.
"""
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.logistics.models import CODRemittance, CODRemittanceStatus
from app.modules.orders.models import Order, OrderStatus
from app.modules.payments.models import Payment, PaymentStatus, PaymentType

# A pentest pass found `mark_collected` accepted any non-terminal order
# status, including one that hadn't even shipped yet (PLACED, CONFIRMED,
# PACKED) — cash can't have changed hands before the courier has
# actually handed the parcel to the customer. Gating on the last two
# statuses in the fulfillment sequence also closes a second gap for
# free: a COD_TOKEN_ADVANCE order can only reach either of these after
# its advance has been paid (the ALLOWED_TRANSITIONS graph requires
# passing through CONFIRMED first, which for that payment type only
# happens once the webhook confirms the gateway payment), so there's no
# separate "unpaid advance" check needed here.
_COLLECTABLE_STATUSES = (OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED)


def _round2(value: float | Decimal) -> Decimal:
    """Quantizes to the same 2 decimal places `Numeric(10, 2)` actually
    stores. A pentest pass found collected/remitted amounts compared as
    raw, unrounded floats — 100.004 collected vs. 100.001 remitted both
    store as ₹100.00 but compared as different numbers, flagging a false
    DISCREPANCY for two amounts that are the same once actually saved."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def create_remittance_for_order(db: Session, order: Order) -> CODRemittance:
    """Called from orders/service.py::place_order, in the same
    not-yet-committed transaction as the order itself, for every COD /
    COD_TOKEN_ADVANCE order — never for prepaid orders, which have no
    cash-collection step at all."""
    remittance = CODRemittance(order_id=order.id, status=CODRemittanceStatus.PENDING)
    db.add(remittance)
    db.flush()
    return remittance


def void_pending_remittance(db: Session, order: Order) -> None:
    """Called from orders/service.py::transition_order_status when an
    order moves to CANCELLED. See CODRemittanceStatus.VOIDED's own
    comment on why — only ever touches a remittance still PENDING;
    once cash has actually been recorded against it, cancelling the
    order after the fact doesn't erase that history."""
    remittance = db.execute(
        select(CODRemittance).where(CODRemittance.order_id == order.id)
    ).scalar_one_or_none()
    if remittance is not None and remittance.status == CODRemittanceStatus.PENDING:
        remittance.status = CODRemittanceStatus.VOIDED
        db.flush()


def get_remittance_or_404(db: Session, order_id: str, *, for_update: bool = False) -> CODRemittance:
    stmt = select(CODRemittance).where(CODRemittance.order_id == order_id)
    if for_update:
        # A pentest pass found neither mutating endpoint locked this row
        # — two concurrent requests (a re-collection racing a remittance
        # record, or two remittance submissions) could interleave their
        # reads and writes and leave the row in a state neither caller
        # ever actually saw or intended (e.g. REMITTED with a
        # collected_amount that doesn't match either request). Same
        # `with_for_update()` pattern already used for the wallet and
        # compliance modules' own row-locked mutations; never applied to
        # a pure read (get_remittance_out/list_remittances), only the
        # two call sites below that actually mutate the row.
        stmt = stmt.with_for_update()
    remittance = db.execute(stmt).scalar_one_or_none()
    if remittance is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No COD remittance record for this order (it may not be a COD order)"
        )
    return remittance


def _paid_advance_total(db: Session, order_ids: list[str]) -> dict[str, Decimal]:
    if not order_ids:
        return {}
    rows = db.execute(
        select(Payment.order_id, Payment.amount).where(
            Payment.order_id.in_(order_ids),
            Payment.payment_type == PaymentType.COD_TOKEN_ADVANCE,
            Payment.status == PaymentStatus.PAID,
        )
    ).all()
    totals: dict[str, Decimal] = {}
    for order_id, amount in rows:
        totals[order_id] = totals.get(order_id, Decimal("0")) + Decimal(str(amount))
    return totals


def expected_collection_amount(db: Session, order: Order) -> Decimal:
    """What staff should expect the courier to collect on delivery: the
    order total, minus any COD_TOKEN_ADVANCE already paid through the
    gateway before dispatch (that portion was never cash-in-hand, so it
    isn't the courier's to collect or remit) and minus any wallet
    balance the customer redeemed at checkout (F57 — that portion was
    never owed in cash to begin with; a remittance only ever gets
    created for the post-wallet payable amount, see place_order, but
    this stays consistent even if that invariant ever changes)."""
    total = Decimal(str(order.total)) - Decimal(str(order.wallet_amount_used))
    if total < 0:
        total = Decimal("0")
    total -= _paid_advance_total(db, [order.id]).get(order.id, Decimal("0"))
    return total if total > 0 else Decimal("0")


def _to_out_dict(remittance: CODRemittance, order: Order, expected_amount: Decimal) -> dict:
    return {
        "id": remittance.id,
        "order_id": remittance.order_id,
        "collected_amount": float(remittance.collected_amount) if remittance.collected_amount is not None else None,
        "collected_at": remittance.collected_at,
        "remitted_amount": float(remittance.remitted_amount) if remittance.remitted_amount is not None else None,
        "remitted_at": remittance.remitted_at,
        "courier_partner": remittance.courier_partner,
        "status": remittance.status,
        "expected_amount": float(expected_amount),
    }


def mark_collected(
    db: Session, order_id: str, *, collected_amount: float, courier_partner: str | None
) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    # A pentest pass found this only ever blocked CANCELLED — an order
    # still PLACED/CONFIRMED/PACKED/SHIPPED (nothing has reached the
    # customer yet) could still have cash "collected" against it.
    if order.status not in _COLLECTABLE_STATUSES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Cash can only be recorded as collected once the order is out for delivery or delivered",
        )

    remittance = get_remittance_or_404(db, order_id, for_update=True)
    # A pentest pass found this ran regardless of the remittance's
    # current status: re-running it after a REMITTED or DISCREPANCY had
    # already been recorded let staff quietly overwrite the collected
    # amount (and, from there, re-remit a "matching" figure) — a short
    # payment already flagged as a discrepancy could be laundered into a
    # clean REMITTED with nothing left showing the original gap.
    if remittance.status not in (CODRemittanceStatus.PENDING, CODRemittanceStatus.COLLECTED):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"This remittance has already been {remittance.status.value} and can no longer be re-collected",
        )
    collected = _round2(collected_amount)
    expected = expected_collection_amount(db, order)
    remittance.collected_amount = collected
    remittance.collected_at = utcnow()
    remittance.courier_partner = courier_partner or order.courier_partner
    # A pentest pass found nothing ever compared the collected amount
    # against what the order actually owes — a ₹1 collection on a
    # ₹5,000 order was recorded as a clean COLLECTED, identical in
    # every way to a correct one, with zero signal anywhere that
    # anything was wrong. Flagging the mismatch immediately (rather
    # than waiting for the remit step, which only ever compared against
    # this same, already-wrong collected_amount) surfaces it the moment
    # it happens, the same way COD-5 already does for the remit side.
    remittance.status = (
        CODRemittanceStatus.COLLECTED if collected == expected else CODRemittanceStatus.DISCREPANCY
    )
    db.flush()
    return _to_out_dict(remittance, order, expected)


def record_remittance(db: Session, order_id: str, *, remitted_amount: float) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot record a remittance for a cancelled order")

    remittance = get_remittance_or_404(db, order_id, for_update=True)
    if remittance.status != CODRemittanceStatus.COLLECTED:
        # A pentest pass found this also accepted a remittance already
        # sitting at DISCREPANCY, silently overwriting the original
        # figures with whatever was entered this time and erasing any
        # sign the two numbers had ever disagreed. Once flagged, a
        # discrepancy is a reviewed, terminal record — correcting one
        # is a deliberate follow-up outside this single-shot endpoint,
        # not another unaudited overwrite of it. (COD-4's own
        # "not yet collected" case is folded into this same check.)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Cannot record a remittance before the COD amount has been marked collected, "
            "or after a discrepancy has already been recorded for it",
        )
    if remittance.collected_amount is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The collected amount is missing")
    remitted = _round2(remitted_amount)
    expected = expected_collection_amount(db, order)
    remittance.remitted_amount = remitted
    remittance.remitted_at = utcnow()
    remittance.status = (
        CODRemittanceStatus.REMITTED
        if remitted == _round2(remittance.collected_amount)
        else CODRemittanceStatus.DISCREPANCY  # COD-5
    )
    db.flush()
    return _to_out_dict(remittance, order, expected)


def get_remittance_out(db: Session, order_id: str) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    remittance = get_remittance_or_404(db, order_id)
    return _to_out_dict(remittance, order, expected_collection_amount(db, order))


def list_remittances(
    db: Session, *, status_filter: CODRemittanceStatus | None = None, limit: int = 100, offset: int = 0
) -> list[dict]:
    stmt = select(CODRemittance).order_by(CODRemittance.created_at.desc()).limit(limit).offset(offset)
    if status_filter is not None:
        stmt = stmt.where(CODRemittance.status == status_filter)
    remittances = db.execute(stmt).scalars().all()
    if not remittances:
        return []

    # A pentest pass found this ran two extra queries (the order, then
    # its payments) per row with no pagination at all — every remittance
    # ever created, forever, on one request. Batch-loaded here instead:
    # one query for every order this page needs, one for every paid
    # token-advance payment across all of them.
    order_ids = [r.order_id for r in remittances]
    orders_by_id = {o.id: o for o in db.execute(select(Order).where(Order.id.in_(order_ids))).scalars().all()}
    advance_totals = _paid_advance_total(db, order_ids)

    out = []
    for remittance in remittances:
        order = orders_by_id.get(remittance.order_id)
        if order is None:
            continue  # orders are never hard-deleted in this schema; defensive only
        total = Decimal(str(order.total)) - Decimal(str(order.wallet_amount_used))
        if total < 0:
            total = Decimal("0")
        total -= advance_totals.get(order.id, Decimal("0"))
        expected = total if total > 0 else Decimal("0")
        out.append(_to_out_dict(remittance, order, expected))
    return out
