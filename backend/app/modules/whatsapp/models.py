"""WhatsApp send log — Reconciled Spec "Notifications, Settings & Audit"
schema domain.

`phone` is an addition beyond the summarized consolidated schema table
(which lists only customer_id/order_id): a send needs a real destination
number even when there's no Customer row to join to at all — `low_stock_alert`
goes to the owner's own number (store_settings-adjacent, not a customer),
and logging only a nullable customer_id would leave that send unattributable
to any recipient in the log itself.
"""
import enum

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class WhatsAppStatus(str, enum.Enum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    # F69 — populated only via the Meta Cloud API status-callback webhook
    # (whatsapp/router.py); a send that never reaches Meta's delivery
    # network at all (blocked number, outside the 24h session window)
    # stays at SENT forever without this — "sent" only ever meant "Meta's
    # API accepted the call", never "a phone actually received it".
    DELIVERED = "delivered"
    READ = "read"


class WhatsAppLog(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "whatsapp_logs"

    customer_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=True, index=True
    )
    order_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    template_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # `length=32`, explicit rather than left to `Enum`'s own auto-sizing:
    # a pentest pass found the original (WP07) migration let autogenerate
    # size this column to fit only the three original member *names*
    # ('QUEUED'/'SENT'/'FAILED' — `native_enum=False` stores the name, not
    # `.value`), a bare VARCHAR(6) that the F69 DELIVERED/READ additions
    # (see WhatsAppStatus above) immediately overflowed on real Postgres
    # (SQLite enforces no such length, so the test suite alone never
    # caught it — only a live run against Postgres did). Fixed with
    # migration 9f21666fbdc7; pinning the length here now means a future
    # new member can't silently reopen the same gap.
    status: Mapped[WhatsAppStatus] = mapped_column(
        Enum(WhatsAppStatus, native_enum=False, length=32), default=WhatsAppStatus.QUEUED, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # A pentest pass found Celery's own at-least-once delivery guarantee
    # (a worker crash after a send succeeds but before the broker gets
    # the ack redelivers the exact same task, same task id) had nothing
    # here to catch it — dispatch had no dedup check at all, so a
    # redelivered task sent the same WhatsApp message twice. Set from
    # the bound task's own `self.request.id` (app/tasks/notification_tasks.py);
    # NULL for the rare direct (non-Celery) caller, e.g. a test calling
    # whatsapp/service.py::send_template straight — those aren't subject
    # to broker redelivery, so there's nothing to dedup against.
    celery_task_id: Mapped[str | None] = mapped_column(String(155), nullable=True, index=True)
    # F69 — Meta's own message id (`messages[0].id` from a successful
    # send), captured so the status-callback webhook can find the row a
    # later delivered/read/failed event refers to. NULL for a row that
    # never reached SENT (the id doesn't exist yet) or predates this
    # column.
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    # F70 — set only by marketing/service.py::execute_broadcast_send, so a
    # resumed broadcast (a worker crashed mid-campaign; see
    # BroadcastStatus.SENDING's own staleness-recovery comment) can tell
    # who it already reached by querying real send records instead of
    # trusting an in-memory counter that died with the earlier attempt.
    # NULL for every non-broadcast send (order/OTP/wishlist/... — the vast
    # majority of rows in this table).
    broadcast_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("broadcasts.id"), nullable=True, index=True
    )
