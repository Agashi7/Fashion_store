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
