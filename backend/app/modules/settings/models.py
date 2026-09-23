"""Store Settings & Serviceability — Reconciled Spec Module 14 / Module 2.6.

`StoreSettings` is a genuine single row: the primary key is hardcoded to 1
and a CHECK constraint enforces it at the database level, not just in the
service layer, so the single-row invariant survives even a bug that skips
the service (WP02-T07 done-when).
"""
from sqlalchemy import Boolean, CheckConstraint, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UpdatedAtMixin


class StoreSettings(UpdatedAtMixin, Base):
    __tablename__ = "store_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        # A pentest pass found `return_window_days` had no upper bound
        # at the service layer — settings/schemas.py::StoreSettingsUpdateIn
        # now rejects it there, but this is the same "belt and suspenders,
        # not just the service layer" reasoning `single_row` above already
        # documents: a 1e9-day window overflowed Python's own datetime
        # range in returns/service.py::request_return, crashing every
        # return request with a raw 500.
        CheckConstraint("return_window_days >= 1 AND return_window_days <= 365", name="return_window_days_range"),
        # Same "belt and suspenders, not just the service layer" reasoning
        # as return_window_days_range above — a pentest pass found a
        # negative `default_tax_rate_percent` (e.g. -50) *reduced* an
        # order's total instead of taxing it; settings/schemas.py now
        # rejects it there, but this is the real, always-enforced floor.
        # The column is `Numeric(4, 2)` below, whose own storage already
        # refuses anything that doesn't round to strictly less than 100.
        CheckConstraint("default_tax_rate_percent >= 0", name="default_tax_rate_percent_non_negative"),
        # Same reasoning again — a pentest pass found a negative
        # `cod_token_advance_amount` (e.g. -50) reached
        # `min(cod_token_advance_amount, payable_total)` in
        # orders/service.py::place_order unclamped, creating a
        # negative-amount Payment row and passing a negative paise amount
        # to the payment gateway.
        CheckConstraint("cod_token_advance_amount > 0", name="cod_token_advance_amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)

    business_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    gst_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    home_state: Mapped[str] = mapped_column(String(100), nullable=False, default="Tamil Nadu")
    # F19 — the storefront Contact page's real address, both displayed
    # there and used as the query for a real Google Maps embed. Optional:
    # None means neither renders, rather than a placeholder address.
    store_address: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Encrypted JSON blob (account_holder_name, account_number, ifsc_code,
    # bank_name) — see app.core.encryption and Open Question #4. Never
    # exposed unencrypted through any API response.
    bank_account_details_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Module 4.3 — self-service cancellation cut-off, an order status name
    # (e.g. "packed"): allowed strictly before the order reaches this status.
    cancellation_cutoff_status: Mapped[str] = mapped_column(String(30), nullable=False, default="packed")

    # Module 2.7 / 3.2 — COD eligibility + optional token advance.
    cod_max_order_value: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    cod_token_advance_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cod_token_advance_amount: Mapped[float] = mapped_column(Numeric(10, 2), default=50, nullable=False)

    # Module 6.2 — off by default (moderation queue on) per Open Question #7.
    reviews_auto_publish: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Module 4.4 — self-service return window, in days.
    return_window_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)

    # Module 2.9 — GST rate applied uniformly across the catalog. Real GST
    # has per-category apparel slabs (5%/12% by price threshold at various
    # points) that neither source document specifies; rather than guess at
    # tax law, v1 applies one configurable store-wide rate the owner sets
    # here. Per-product/category slab rates are a real gap to flag with the
    # accountant at the G1 sign-off (Master Plan §5 Gate G1), not something
    # to hardcode a guess for now.
    # `server_default` (not just the Python-side `default`) matters here:
    # this column was added by a later migration to an already-single-row
    # table, and PostgreSQL refuses `ADD COLUMN ... NOT NULL` on a non-empty
    # table with no server-side default to backfill the existing row with.
    default_tax_rate_percent: Mapped[float] = mapped_column(
        Numeric(4, 2), default=5.0, server_default="5.00", nullable=False
    )


class ServiceablePincode(Base):
    __tablename__ = "serviceable_pincodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pincode: Mapped[str] = mapped_column(String(10), unique=True, index=True, nullable=False)
    area_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    cod_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    cod_max_order_value_override: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    standard_delivery_days: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
