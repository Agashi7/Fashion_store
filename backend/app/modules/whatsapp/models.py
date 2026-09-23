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


class WhatsAppLog(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "whatsapp_logs"

    customer_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=True, index=True
    )
    order_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    template_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[WhatsAppStatus] = mapped_column(
        Enum(WhatsAppStatus, native_enum=False), default=WhatsAppStatus.QUEUED, nullable=False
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
