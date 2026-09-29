"""Order lifecycle — Reconciled Spec Module 4.1 / 10.2, plus the RBAC
attribution added by Resolution Note #1.

Status sequence (Module 4.1): Placed -> Confirmed -> Packed -> Shipped ->
Out for Delivery -> Delivered, with Cancelled and Returned as alternate end
states. The allowed-transition graph itself lives in orders/service.py
(ORD-1), not here — this file only defines the states.
"""
import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import utcnow
from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class OrderStatus(str, enum.Enum):
    PLACED = "placed"
    CONFIRMED = "confirmed"
    PACKED = "packed"
    SHIPPED = "shipped"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    RETURNED = "returned"


class OrderSource(str, enum.Enum):
    ONLINE = "online"
    STAFF_MANUAL = "staff_manual"  # WP14 manual order creation


class Order(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "orders"

    if TYPE_CHECKING:
        # Transaction hand-off metadata, deliberately not database columns.
        _gateway_refund: tuple[Decimal, str]
        _pending_restock_variant_ids: list[str]

    customer_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=True, index=True
    )
    guest_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("addresses.id"), nullable=False)

    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, native_enum=False), default=OrderStatus.PLACED, nullable=False, index=True
    )

    subtotal: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), nullable=False)
    discount: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), default=0, nullable=False)
    cgst_amount: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), default=0, nullable=False)
    sgst_amount: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), default=0, nullable=False)
    igst_amount: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), default=0, nullable=False)
    tax_type: Mapped[str] = mapped_column(String(20), nullable=False)
    total: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), nullable=False)

    coupon_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # F57 — wallet balance redeemed at checkout, debited from
    # wallet_ledger via wallet/service.py::post_wallet_entry in the same
    # transaction as the rest of this order's placement. Deliberately
    # separate from `discount` (the coupon's share): a coupon reduces
    # what's owed, wallet redemption is the customer's own money paying
    # part of what's owed — `total` above stays the full pre-wallet
    # order value so tax/reporting math elsewhere is unaffected; this
    # column is what to subtract from it to get what's actually payable
    # via gateway/COD (see logistics/service.py::expected_collection_amount).
    wallet_amount_used: Mapped[float] = mapped_column(Numeric(10, 2), default=0, server_default="0", nullable=False)

    courier_partner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tracking_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    awb_number: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_by_staff_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("staff.id"), nullable=True
    )
    source: Mapped[OrderSource] = mapped_column(
        Enum(OrderSource, native_enum=False), default=OrderSource.ONLINE, nullable=False
    )

    items: Mapped[list["OrderItem"]] = relationship("OrderItem", back_populates="order")
    status_logs: Mapped[list["OrderStatusLog"]] = relationship(
        "OrderStatusLog", back_populates="order", order_by="OrderStatusLog.changed_at"
    )


class OrderItem(UUIDPKMixin, Base):
    __tablename__ = "order_items"

    order_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("product_variants.id"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price_at_purchase: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    # This line's own share of the order's coupon discount, snapshotted
    # at placement (orders/service.py::place_order via
    # coupons/service.py::apportion_discount_by_scope) — same reasoning
    # as price_at_purchase itself: freeze the truth now so a return
    # months later refunds what this specific line actually cost, not
    # its full pre-discount price, without re-deriving coupon scope
    # eligibility against product/category data that may have since
    # changed. A pentest pass found returns/service.py::resolve_return
    # ignoring the discount entirely, refunding more than was ever paid.
    discount_amount: Mapped[Decimal | float] = mapped_column(Numeric(10, 2), default=0, server_default="0", nullable=False)

    order: Mapped[Order] = relationship("Order", back_populates="items")


class OrderStatusLog(UUIDPKMixin, Base):
    __tablename__ = "order_status_log"

    order_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("orders.id"), nullable=False, index=True)
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus, native_enum=False), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), default=utcnow, nullable=False)
    # NULL means system- or self-service-triggered (a webhook confirming
    # payment, a customer's own cancellation) — 10.2's accountability
    # requirement is specifically about *staff* actions, so this column
    # is only ever populated for an admin-initiated change (WP08-T41).
    changed_by_staff_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("staff.id"), nullable=True
    )

    order: Mapped[Order] = relationship("Order", back_populates="status_logs")
