"""Payments & Order Financials — Reconciled Spec Module 3.

`webhook_logs` carries the idempotency guard: a unique constraint on
(source, event_type, payload_hash) means a replayed webhook delivery
raises an IntegrityError on the second insert attempt, which
`service.handle_webhook_event` catches and treats as a no-op (PAY-2).
"""
import enum

from sqlalchemy import Boolean, Enum, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class PaymentType(str, enum.Enum):
    PREPAID_FULL = "prepaid_full"
    COD = "cod"
    COD_TOKEN_ADVANCE = "cod_token_advance"


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    AUTHORIZED = "authorized"
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"


class Payment(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "payments"

    order_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=False, index=True)
    razorpay_order_id: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payment_type: Mapped[PaymentType] = mapped_column(Enum(PaymentType, native_enum=False), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, native_enum=False), default=PaymentStatus.PENDING, nullable=False
    )
    amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)


class WebhookLog(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "webhook_logs"
    __table_args__ = (UniqueConstraint("source", "event_type", "payload_hash", name="uq_webhook_dedupe"),)

    source: Mapped[str] = mapped_column(String(50), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    processed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
