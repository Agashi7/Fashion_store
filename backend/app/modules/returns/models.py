"""Return / exchange requests — Reconciled Spec Module 4.4, 10.6.

Ref: Master Plan WP12. Per the spec's own note on this table: "the
original schema only had 'returned' as a bare order status with no
request/reason/photo workflow behind it."

`refund_type` is only ever set at resolution (Module 10.6): prepaid
orders refund through the payment gateway; COD orders — which never had
gateway-captured cash to refund — go to store credit instead (REV-3,
returns/service.py). WP13 added the wallet_ledger table and the actual
crediting step, so both refund_type paths now resolve straight to
REFUNDED — see the ReturnStatus.APPROVED note below.
"""
import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.db.mixins import UUID_LENGTH, UUIDPKMixin


class ReturnReason(str, enum.Enum):
    SIZE_FIT = "size_fit"
    DAMAGED = "damaged"
    WRONG_ITEM = "wrong_item"
    QUALITY_ISSUE = "quality_issue"
    CHANGED_MIND = "changed_mind"
    OTHER = "other"


class ReturnStatus(str, enum.Enum):
    REQUESTED = "requested"
    # Not currently reached by returns/service.py::resolve_return — both
    # refund_type paths (gateway and store credit) complete synchronously
    # to REFUNDED as of WP13. Kept defined (schema-compatible, no
    # migration impact) as a reserved intermediate state for a future
    # two-step or manual-exchange resolution flow, not a live one today.
    APPROVED = "approved"
    REJECTED = "rejected"
    REFUNDED = "refunded"


class RefundType(str, enum.Enum):
    GATEWAY_REFUND = "gateway_refund"
    STORE_CREDIT = "store_credit"


class Return(UUIDPKMixin, Base):
    __tablename__ = "returns"

    order_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=False, index=True)
    order_item_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("order_items.id"), nullable=False, index=True
    )
    reason: Mapped[ReturnReason] = mapped_column(Enum(ReturnReason, native_enum=False), nullable=False)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[ReturnStatus] = mapped_column(
        Enum(ReturnStatus, native_enum=False), default=ReturnStatus.REQUESTED, nullable=False
    )
    refund_type: Mapped[RefundType | None] = mapped_column(Enum(RefundType, native_enum=False), nullable=True)
    # NEW beyond the spec's summarized columns, same "documented addition"
    # pattern as prior WPs (e.g. whatsapp_logs.phone) — staff's own note on
    # why a request was approved/rejected, shown back to the customer.
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
