"""Broadcast Messaging — Reconciled Spec Module 12.3.

Ref: Master Plan WP20. Per the spec's own note: broadcast "needs a new
broadcasts table (id, message_template, target_segment, scheduled_at,
sent_count, status)... none of which the notification-only WhatsApp
architecture was designed for" — Phase 1-2's WhatsApp send path only
ever fires from an order/account event a shopper triggered; this is the
first bulk, owner-initiated send.

`created_at`/`updated_at` are additions beyond the spec's literal
column list (same "documented addition" pattern as returns.resolution_note,
whatsapp_logs.phone, etc.) — every other NEW table in this codebase
carries at least one timestamp, and an admin broadcast list needs one to
sort by; `updated_at` doubles as "when did this last change status"
(queued/sending/sent/failed) since there's no separate sent_at column
in the spec's schema either.
"""
import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UpdatedAtMixin, UUIDPKMixin


class BroadcastTargetSegment(str, enum.Enum):
    # The only segment v1 implements: every customers.marketing_consent
    # row (Module 7.3's opt-in). The column exists for future segments
    # (by purchase history, by category, ...) the spec never specifies —
    # inventing those now would be guessing, not building from the spec.
    ALL_OPTED_IN = "all_opted_in"


class BroadcastStatus(str, enum.Enum):
    DRAFT = "draft"  # created, not yet dispatched — safe, no sends have happened
    SCHEDULED = "scheduled"  # dispatched: either queued for immediate send or an ETA-scheduled Celery task is pending
    SENDING = "sending"  # the batch task is actively iterating recipients
    SENT = "sent"
    FAILED = "failed"
    # F70 — a pentest pass found no way to call off a SCHEDULED broadcast
    # before it actually sends; POST /marketing/broadcasts/{id}/cancel is
    # SCHEDULED-only (once SENDING has genuinely started, some recipients
    # may already have it — cancelling mid-send would just abandon the
    # rest inconsistently, not "call it off").
    CANCELLED = "cancelled"


class Broadcast(UUIDPKMixin, TimestampMixin, UpdatedAtMixin, Base):
    __tablename__ = "broadcasts"

    # A template *name* registered in whatsapp/templates.py with
    # category="marketing" — validated at creation time
    # (marketing/service.py::create_broadcast), not a freeform message
    # string: Meta's Cloud API requires a pre-approved template for any
    # marketing-category send.
    message_template: Mapped[str] = mapped_column(String(100), nullable=False)
    target_segment: Mapped[BroadcastTargetSegment] = mapped_column(
        Enum(BroadcastTargetSegment, native_enum=False), default=BroadcastTargetSegment.ALL_OPTED_IN, nullable=False
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # F32 — the real recipient count the send actually targeted,
    # captured once the batch send genuinely begins (execute_broadcast_
    # send, not the earlier draft->scheduled dispatch step, since a
    # future eta-scheduled send's real target list can only be known
    # once sending actually starts). Null for a broadcast never sent —
    # a real "not yet known" rather than a fabricated 0.
    target_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # `length=32`, explicit rather than left to `Enum`'s own auto-sizing:
    # F69 already found the identical bug on whatsapp_logs.status — a
    # migration-generated width sized to fit only the enum members that
    # existed at the time, silently overflowing (a real Postgres
    # `StringDataRightTruncation`, invisible to the SQLite test suite)
    # the moment a new, longer member gets added later. Pinning this now
    # means CANCELLED (and any future value) can't reopen that gap.
    status: Mapped[BroadcastStatus] = mapped_column(
        Enum(BroadcastStatus, native_enum=False, length=32), default=BroadcastStatus.DRAFT, nullable=False
    )
