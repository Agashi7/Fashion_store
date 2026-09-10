"""Cart & Checkout — Reconciled Spec Module 2.1/2.2.

`carts.customer_id` is nullable with a `guest_session_token` alongside it
(Resolution Note #2 / Master Plan D2) so a cart can belong to either a
registered customer or an anonymous guest device.

`carts.coupon_code` is an addition beyond the spec's summarized consolidated
schema table: the cart needs somewhere to remember which coupon the shopper
selected while still browsing (Module 2.8), re-validated at every read
rather than trusted — same pattern as the products_secondary_categories /
fabric/tags additions in WP04.

`carts.updated_at` and `carts.last_reminder_sent_at` are further additions,
both for Master Plan WP21's abandoned-cart reminders: `created_at` alone
never moves again after the cart's first row is inserted, so there was
previously no column recording "when did this cart last actually change"
(`cart_items` doesn't carry a timestamp of its own either) — WP21's beat
scan needs that to tell an idle cart from a live one. `updated_at` is set
explicitly wherever cart/service.py mutates line items (SQLAlchemy's
`onupdate` alone wouldn't fire here: adding/removing a `CartItem` child row
never issues an UPDATE against the parent `carts` row). `last_reminder_sent_at`
exists purely to stop the same idle cart being re-reminded on every beat
tick — see cart/service.py's abandoned-cart scan for how the two together
allow exactly one reminder per abandonment episode.
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UpdatedAtMixin, UUIDPKMixin


class Cart(UUIDPKMixin, TimestampMixin, UpdatedAtMixin, Base):
    __tablename__ = "carts"

    customer_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("customers.id"), nullable=True, unique=True, index=True
    )
    guest_session_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    coupon_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    last_reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)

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
