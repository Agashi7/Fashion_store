"""Store credit / wallet ledger — Reconciled Spec Module 11.3.

Ref: Master Plan WP13. Per the spec's own note: "11.3 is entirely
absent from the original architecture, which had no store-credit
concept at all." `customers.wallet_balance` (added in WP03) is a
denormalised cache kept in sync by wallet/service.py::post_wallet_entry
— every mutation of it goes through that one function so the cache
can never drift from the sum of its ledger entries.

`created_by_staff_id` is NOT NULL, unlike order_status_log's equivalent
column: every wallet entry in v1 is staff-attributable, either a
manual adjustment (wallet/router.py) or the staff member who approved a
store-credit return resolution (returns/service.py) — there is no
system-triggered wallet mutation with nobody to attribute it to.
"""
import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.db.mixins import UUID_LENGTH, UUIDPKMixin


class WalletTransactionType(str, enum.Enum):
    CREDIT = "credit"
    DEBIT = "debit"


class WalletLedger(UUIDPKMixin, Base):
    __tablename__ = "wallet_ledger"

    customer_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=False, index=True
    )
    order_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=True)
    type: Mapped[WalletTransactionType] = mapped_column(Enum(WalletTransactionType, native_enum=False), nullable=False)
    # Always positive — `type` carries the direction, matching the spec's
    # own column list (a signed amount would double-encode the same fact).
    amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    created_by_staff_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("staff.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)
