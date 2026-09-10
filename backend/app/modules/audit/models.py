"""Audit Log — Reconciled Spec Module 13.2."""
from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class AuditLog(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "audit_log"

    staff_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("staff.id"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    before_value_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_value_json: Mapped[str | None] = mapped_column(Text, nullable=True)
