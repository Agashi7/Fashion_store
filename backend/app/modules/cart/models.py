"""Cart & Checkout — Reconciled Spec Module 2.1/2.2.

`carts.customer_id` is nullable with a `guest_session_token` alongside it
(Resolution Note #2 / Master Plan D2) so a cart can belong to either a
registered customer or an anonymous guest device.

`carts.coupon_code` is an addition beyond the spec's summarized consolidated
schema table: the cart needs somewhere to remember which coupon the shopper
selected while still browsing (Module 2.8), re-validated at every read
rather than trusted — same pattern as the products_secondary_categories /
fabric/tags additions in WP04.
"""
from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class Cart(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "carts"

    customer_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=True, unique=True, index=True
    )
    guest_session_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    coupon_code: Mapped[str | None] = mapped_column(String(50), nullable=True)

    items: Mapped[list["CartItem"]] = relationship(
        "CartItem", back_populates="cart", cascade="all, delete-orphan"
    )


class CartItem(UUIDPKMixin, Base):
    __tablename__ = "cart_items"

    cart_id: Mapped[str] = mapped_column(String(UUID_LENGTH), ForeignKey("carts.id"), nullable=False, index=True)
    variant_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("product_variants.id"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    cart: Mapped[Cart] = relationship("Cart", back_populates="items")
