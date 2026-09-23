"""COD reconciliation — Reconciled Spec Module 10.5.

Ref: Master Plan WP11. Business rules follow the existing COD- prefix
(COD-1/COD-2/COD-3 are the checkout-time eligibility rules in
orders/service.py and settings/service.py):

    COD-4 — a remittance can only move to "remitted" once it has first
    been marked "collected"; cash can't be handed back that was never
    recorded as taken.
    COD-5 — a remitted amount that doesn't match what was collected is
    flagged as a discrepancy rather than silently accepted as settled,
    so the owner can chase the gap with the courier instead of it
    disappearing into a "remitted" status that overstates reality.
"""
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.logistics.models import CODRemittance, CODRemittanceStatus
from app.modules.orders.models import Order, OrderStatus
from app.modules.payments.models import Payment, PaymentStatus, PaymentType


def create_remittance_for_order(db: Session, order: Order) -> CODRemittance:
    """Called from orders/service.py::place_order, in the same
    not-yet-committed transaction as the order itself, for every COD /
    COD_TOKEN_ADVANCE order — never for prepaid orders, which have no
    cash-collection step at all."""
    remittance = CODRemittance(order_id=order.id, status=CODRemittanceStatus.PENDING)
    db.add(remittance)
    db.flush()
    return remittance


def get_remittance_or_404(db: Session, order_id: str) -> CODRemittance:
    remittance = db.execute(
        select(CODRemittance).where(CODRemittance.order_id == order_id)
    ).scalar_one_or_none()
    if remittance is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No COD remittance record for this order (it may not be a COD order)"
        )
    return remittance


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
    advance_payments = db.execute(
        select(Payment).where(
            Payment.order_id == order.id,
            Payment.payment_type == PaymentType.COD_TOKEN_ADVANCE,
            Payment.status == PaymentStatus.PAID,
        )
    ).scalars().all()
    for payment in advance_payments:
        total -= Decimal(str(payment.amount))
    return total if total > 0 else Decimal("0")


def _to_out_dict(db: Session, remittance: CODRemittance, order: Order) -> dict:
    return {
        "id": remittance.id,
        "order_id": remittance.order_id,
        "collected_amount": float(remittance.collected_amount) if remittance.collected_amount is not None else None,
        "collected_at": remittance.collected_at,
        "remitted_amount": float(remittance.remitted_amount) if remittance.remitted_amount is not None else None,
        "remitted_at": remittance.remitted_at,
        "courier_partner": remittance.courier_partner,
        "status": remittance.status,
        "expected_amount": float(expected_collection_amount(db, order)),
    }


def mark_collected(
    db: Session, order_id: str, *, collected_amount: float, courier_partner: str | None
) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot record a COD collection for a cancelled order")

    remittance = get_remittance_or_404(db, order_id)
    remittance.collected_amount = collected_amount
    remittance.collected_at = utcnow()
    remittance.courier_partner = courier_partner or order.courier_partner
    remittance.status = CODRemittanceStatus.COLLECTED
    db.flush()
    return _to_out_dict(db, remittance, order)


def record_remittance(db: Session, order_id: str, *, remitted_amount: float) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")

    remittance = get_remittance_or_404(db, order_id)
    if remittance.status not in (CODRemittanceStatus.COLLECTED, CODRemittanceStatus.DISCREPANCY):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Cannot record a remittance before the COD amount has been marked collected",  # COD-4
        )
    remittance.remitted_amount = remitted_amount
    remittance.remitted_at = utcnow()
    remittance.status = (
        CODRemittanceStatus.REMITTED
        if Decimal(str(remitted_amount)) == Decimal(str(remittance.collected_amount))
        else CODRemittanceStatus.DISCREPANCY  # COD-5
    )
    db.flush()
    return _to_out_dict(db, remittance, order)


def get_remittance_out(db: Session, order_id: str) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    remittance = get_remittance_or_404(db, order_id)
    return _to_out_dict(db, remittance, order)


def list_remittances(db: Session, *, status_filter: CODRemittanceStatus | None = None) -> list[dict]:
    stmt = select(CODRemittance).order_by(CODRemittance.created_at.desc())
    if status_filter is not None:
        stmt = stmt.where(CODRemittance.status == status_filter)
    remittances = db.execute(stmt).scalars().all()
    out = []
    for remittance in remittances:
        order = db.get(Order, remittance.order_id)
        if order is None:
            continue  # orders are never hard-deleted in this schema; defensive only
        out.append(_to_out_dict(db, remittance, order))
    return out
