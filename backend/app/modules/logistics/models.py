"""COD reconciliation — Reconciled Spec Module 10.5.

`cod_remittances` tracks cash the courier collects on delivery against
cash the courier actually hands back to the store over time — the
original schema had no concept of that gap at all (Module 10 Technical
Implementation notes: "entirely absent from the original schema").

One row per order, created at order-placement time for every COD /
COD_TOKEN_ADVANCE order (see orders/service.py::place_order) so the
reconciliation screen lists every COD order from day one, not only the
ones staff have already touched. Courier assignment itself
(orders.courier_partner/tracking_number/awb_number, Module 10.4) lives
on the Order model, not here — this table only tracks the cash side.
"""
import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class CODRemittanceStatus(str, enum.Enum):
    PENDING = "pending"  # cash not yet reported collected
    COLLECTED = "collected"  # courier holds the cash, not yet remitted to the store
    REMITTED = "remitted"  # remitted_amount matches collected_amount
    DISCREPANCY = "discrepancy"  # collected/remitted amount doesn't match what's owed (COD-5)
    # A pentest pass found a cancelled order's still-PENDING remittance
    # was left exactly as-is — the reconciliation screen had no way to
    # tell "still waiting on the courier" from "this order was cancelled,
    # there's nothing to collect." orders/service.py::transition_order_status
    # moves a PENDING remittance here when its order is cancelled; a
    # remittance where cash already changed hands (COLLECTED/DISCREPANCY/
    # REMITTED) is left untouched regardless.
    VOIDED = "voided"


class CODRemittance(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "cod_remittances"

    order_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("orders.id"), nullable=False, unique=True, index=True
    )
    collected_amount: Mapped[Decimal | float | None] = mapped_column(Numeric(10, 2), nullable=True)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    remitted_amount: Mapped[Decimal | float | None] = mapped_column(Numeric(10, 2), nullable=True)
    remitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    # Snapshot, independent of orders.courier_partner: a shipment can be
    # re-assigned to a different courier after collection, and this table
    # should keep recording which courier actually took the cash.
    courier_partner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[CODRemittanceStatus] = mapped_column(
        Enum(CODRemittanceStatus, native_enum=False), default=CODRemittanceStatus.PENDING, nullable=False
    )
