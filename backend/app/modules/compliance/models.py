"""Account Deletion & Data Export — Reconciled Spec Module 5.4.

Ref: Master Plan WP18. Per the spec's own note: "this is a DPDP-mandated
capability entirely absent from the original architecture." The 30-day
SLA (Open Question #9) is resolved in the Master Plan's own Open
Questions table ("DPDP request SLA (days) ... 30 days, enforced
in-workflow") — compliance/service.py computes and surfaces a due date
and an is_overdue flag from it; there is no periodic/cron job in this
codebase to auto-escalate an overdue request, so "enforced" here means
visible to Owner in the admin queue, not automated.
"""
import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.db.mixins import UUID_LENGTH, UUIDPKMixin


class DataRequestType(str, enum.Enum):
    EXPORT = "export"
    DELETION = "deletion"


class DataRequestStatus(str, enum.Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    REJECTED = "rejected"


class DataRequest(UUIDPKMixin, Base):
    __tablename__ = "data_requests"

    customer_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("customers.id"), nullable=False, index=True)
    type: Mapped[DataRequestType] = mapped_column(Enum(DataRequestType, native_enum=False), nullable=False)
    status: Mapped[DataRequestStatus] = mapped_column(
        Enum(DataRequestStatus, native_enum=False), default=DataRequestStatus.PENDING, nullable=False
    )
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    handled_by_staff_id: Mapped[str | None] = mapped_column(String(UUID_LENGTH), ForeignKey("staff.id"), nullable=True)
    # NEW beyond the spec's summarized columns, same "documented addition"
    # pattern as returns.resolution_note — a rejected DPDP request needs a
    # reason on file, not a bare status flip.
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
