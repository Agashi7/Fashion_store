from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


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


class StoreSettingsUpdateIn(BaseModel):
    business_name: str | None = None
    gst_number: str | None = None
    home_state: str | None = None
    store_address: str | None = None
    bank_details: BankDetailsIn | None = None
    cancellation_cutoff_status: str | None = None
    cod_max_order_value: float | None = None
    cod_token_advance_enabled: bool | None = None
    cod_token_advance_amount: float | None = None
    reviews_auto_publish: bool | None = None
    # A pentest pass found this had no upper bound — setting it to
    # 1_000_000_000 made every return request crash with a raw 500
    # (`delivered_at + timedelta(days=...)` overflowing Python's
    # datetime range). 365 is a generous real-world ceiling (a full
    # year's return window) for a single-store owner setting.
    return_window_days: int | None = Field(default=None, ge=1, le=365)
    default_tax_rate_percent: float | None = None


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


class ServiceablePincodeIn(BaseModel):
    pincode: str = Field(..., min_length=6, max_length=6)
    area_name: str | None = None
    is_active: bool = True
    cod_enabled: bool = True
    cod_max_order_value_override: float | None = None
    standard_delivery_days: int = 3


class ServiceablePincodeUpdateIn(BaseModel):
    area_name: str | None = None
    is_active: bool | None = None
    cod_enabled: bool | None = None
    cod_max_order_value_override: float | None = None
    standard_delivery_days: int | None = None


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
