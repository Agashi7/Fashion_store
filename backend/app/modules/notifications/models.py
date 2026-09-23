"""Email send log — Reconciled Spec Module 4.6.

Mirrors whatsapp/models.py::WhatsAppLog closely (see WP07) — same
shape, same reasoning, `to_email` in place of `phone`.
"""
import enum

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class EmailStatus(str, enum.Enum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"


class EmailLog(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "email_logs"

    customer_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=True, index=True
    )
    order_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=True)
    to_email: Mapped[str] = mapped_column(String(255), nullable=False)
    template_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[EmailStatus] = mapped_column(
        Enum(EmailStatus, native_enum=False), default=EmailStatus.QUEUED, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # See whatsapp/models.py::WhatsAppLog.celery_task_id's own comment —
    # same dedup fix, same reasoning, mirrored here.
    celery_task_id: Mapped[str | None] = mapped_column(String(155), nullable=True, index=True)
