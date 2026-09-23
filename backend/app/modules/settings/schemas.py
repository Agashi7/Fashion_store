from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BankDetailsIn(BaseModel):
    account_holder_name: str
    account_number: str = Field(..., min_length=4)
    ifsc_code: str
    bank_name: str


class BankDetailsMaskedOut(BaseModel):
    account_holder_name: str
    account_number_masked: str
    ifsc_code: str
    bank_name: str


# Module 4.3's self-service cancellation cutoff (orders/service.py's own
# `_FORWARD_SEQUENCE`) is only ever measured against an order's forward
# progress through PLACED..DELIVERED — CANCELLED/RETURNED are terminal
# states an order reaches *from* one of these, never a point a shopper's
# own cancellation window is measured up to. A pentest pass found nothing
# rejected saving one of those (or an outright garbage string) here:
# `self_service_cancel` silently fell back to "packed" for any value it
# couldn't place in that sequence, so the owner's saved setting was
# quietly ignored rather than either applied or refused up front.
_VALID_CANCELLATION_CUTOFF_STATUSES = {
    "placed", "confirmed", "packed", "shipped", "out_for_delivery", "delivered",
}

# Every one of these backs a NOT NULL database column (see
# settings/models.py) — sending JSON `null` for one is different from
# omitting it: `exclude_unset=True` (settings/service.py::update_settings)
# only drops an *omitted* field, so an explicit null for one of these
# reached `setattr()` and then a raw, uncaught IntegrityError from
# Postgres's own NOT NULL constraint, a 500 instead of a clean validation
# error. `gst_number`, `store_address`, and `bank_details` are correctly
# nullable columns and are deliberately not in this set.
_NOT_NULL_FIELDS = (
    "business_name", "home_state", "cancellation_cutoff_status", "cod_token_advance_enabled",
    "cod_token_advance_amount", "reviews_auto_publish", "return_window_days", "default_tax_rate_percent",
)


class StoreSettingsUpdateIn(BaseModel):
    business_name: str | None = None
    gst_number: str | None = None
    home_state: str | None = None
    store_address: str | None = None
    bank_details: BankDetailsIn | None = None
    cancellation_cutoff_status: str | None = None
    cod_max_order_value: float | None = None
    cod_token_advance_enabled: bool | None = None
    # A pentest pass found this had no lower bound: a negative advance
    # amount reached `min(cod_token_advance_amount, payable_total)` in
    # orders/service.py::place_order unclamped, so the smaller (negative)
    # value won and a negative-amount Payment row was created — passed to
    # the gateway as a negative paise amount. `gt=0` matches the column's
    # own real-world meaning: a token advance of zero or less isn't one.
    cod_token_advance_amount: float | None = Field(default=None, gt=0)
    reviews_auto_publish: bool | None = None
    # A pentest pass found this had no upper bound — setting it to
    # 1_000_000_000 made every return request crash with a raw 500
    # (`delivered_at + timedelta(days=...)` overflowing Python's
    # datetime range). 365 is a generous real-world ceiling (a full
    # year's return window) for a single-store owner setting.
    return_window_days: int | None = Field(default=None, ge=1, le=365)
    # A pentest pass found this had no bound at all: a negative rate (e.g.
    # -50) *reduced* an order's total instead of taxing it. The upper
    # bound is capped just under 100, not at it: the column is
    # `Numeric(4, 2)` (settings/models.py), which can only hold values
    # that round to strictly less than 10**2 — 100.00 itself overflows it
    # at the database level.
    default_tax_rate_percent: float | None = Field(default=None, ge=0, le=99.99)

    @field_validator(*_NOT_NULL_FIELDS, mode="before")
    @classmethod
    def _reject_explicit_null(cls, value, info):
        if value is None:
            raise ValueError(f"'{info.field_name}' cannot be null — omit it to leave unchanged")
        return value

    @field_validator("cancellation_cutoff_status")
    @classmethod
    def _validate_cancellation_cutoff_status(cls, value: str) -> str:
        if value not in _VALID_CANCELLATION_CUTOFF_STATUSES:
            raise ValueError(
                f"'cancellation_cutoff_status' must be one of {sorted(_VALID_CANCELLATION_CUTOFF_STATUSES)}, "
                f"got '{value}'"
            )
        return value


class StoreSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    business_name: str
    gst_number: str | None
    home_state: str
    store_address: str | None
    bank_details: BankDetailsMaskedOut | None = None
    cancellation_cutoff_status: str
    cod_max_order_value: float | None
    cod_token_advance_enabled: bool
    cod_token_advance_amount: float
    reviews_auto_publish: bool
    return_window_days: int
    default_tax_rate_percent: float
    updated_at: datetime


class StoreContactPublicOut(BaseModel):
    """The safe-to-publish subset of StoreSettings (F19) — the full row
    (`StoreSettingsOut`) stays Owner-only because it also carries GST and
    masked bank details; this is everything the storefront's own Contact
    page and its Google Maps embed need, nothing more."""

    business_name: str
    store_address: str | None


# A pentest pass found a pincode like "ABCDEF" (six characters, so it
# already passed the length-only check below) saved and was then publicly
# reported serviceable by /pincodes/{pincode}/serviceability — a real
# Indian PIN code is always six digits. 365 on the delivery estimate
# mirrors `return_window_days`'s own real-world ceiling; a negative one
# (e.g. -365) was accepted outright and shown to shoppers as-is.
def _validate_pincode_digits(value: str) -> str:
    if not value.isdigit():
        raise ValueError("'pincode' must be exactly 6 digits")
    return value


class ServiceablePincodeIn(BaseModel):
    pincode: str = Field(..., min_length=6, max_length=6)
    area_name: str | None = None
    is_active: bool = True
    cod_enabled: bool = True
    cod_max_order_value_override: float | None = None
    standard_delivery_days: int = Field(default=3, ge=0, le=365)

    @field_validator("pincode")
    @classmethod
    def _pincode_digits(cls, value: str) -> str:
        return _validate_pincode_digits(value)


class ServiceablePincodeUpdateIn(BaseModel):
    area_name: str | None = None
    is_active: bool | None = None
    cod_enabled: bool | None = None
    cod_max_order_value_override: float | None = None
    standard_delivery_days: int | None = Field(default=None, ge=0, le=365)


class ServiceablePincodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pincode: str
    area_name: str | None
    is_active: bool
    cod_enabled: bool
    cod_max_order_value_override: float | None
    standard_delivery_days: int


class ServiceabilityCheckOut(BaseModel):
    serviceable: bool
    cod_enabled: bool = False
    standard_delivery_days: int | None = None
    message: str | None = None
    # A pentest pass found this response never carried the pincode's own
    # `cod_max_order_value_override` at all, so
    # orders/service.py::_check_cod_eligibility had no way to see it and
    # only ever enforced the store-wide `cod_max_order_value` — a ₹100
    # local COD cap on this pincode was silently never applied, and a
    # ₹1,050 COD order sailed through.
    cod_max_order_value_override: float | None = None
