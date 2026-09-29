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
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, text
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
    if TYPE_CHECKING:
        # Post-commit notification hand-off; not a persisted column.
        _pending_restock_variant_id: str | None
    # REV-2 — "at most one active return per order item" was only ever
    # enforced in Python (returns/service.py::request_return's own
    # select-then-insert check), never at the database. A pentest pass
    # found two requests submitted at once (a double-tap is enough) both
    # pass that check and both insert — proved live: a single ₹1000 item
    # credited to a shopper's wallet *twice*, and a later return request
    # for that same item then crashed outright (MultipleResultsFound —
    # request_return's own check assumed at most one active row). A
    # partial unique index closes the actual race, not just the common
    # case: only one of REQUESTED/APPROVED/REFUNDED may exist per
    # order_item_id at a time — REJECTED is deliberately excluded, so a
    # rejected return doesn't block a genuine second attempt.
    __table_args__ = (
        # The WHERE clause matches what actually lands in the `status`
        # column, not `ReturnStatus`'s lowercase `.value`s: `Enum(...,
        # native_enum=False)` stores each member's `.name` ("REQUESTED"),
        # not `.value` ("requested") — confirmed by inspecting a live row
        # rather than assumed, after a first attempt using the lowercase
        # values silently created an index whose WHERE clause matched no
        # row at all, so the "unique" constraint never actually fired.
        Index(
            "uq_returns_active_order_item",
            "order_item_id",
            unique=True,
            postgresql_where=text("status IN ('REQUESTED', 'APPROVED', 'REFUNDED')"),
            sqlite_where=text("status IN ('REQUESTED', 'APPROVED', 'REFUNDED')"),
        ),
    )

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
    # A pentest pass found a gateway refund's own id from Razorpay's
    # response was simply discarded — with nothing recorded but this
    # row's own status, there was no way to reconcile "did this refund
    # actually happen at Razorpay" against Razorpay's own records after
    # the fact, and no way to notice a resolve_return retry that had
    # slipped past the row lock (a commit failure after a real refund
    # already went out) and sent a second one. Set only on the
    # GATEWAY_REFUND path — a pure store-credit resolution has no
    # gateway event to record.
    gateway_refund_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
