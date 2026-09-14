from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OTPRequestIn(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)


class OTPVerifyIn(BaseModel):
    phone: str
    otp: str
    guest_session_token: str | None = None  # merges that guest cart into the account cart (IDN-2)


class EmailLoginIn(BaseModel):
    email: EmailStr
    password: str
    guest_session_token: str | None = None


class EmailRegisterIn(BaseModel):
    name: str
    email: EmailStr
    phone: str
    password: str = Field(..., min_length=8)


class CustomerTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


# --- Google Sign-In (F18) ---------------------------------------------------
#
# Two-step because `customers.phone` is a real NOT NULL/unique column that
# the rest of the app depends on (WhatsApp order/OTP notifications) — Google
# never hands back a phone number, so a brand-new signup can't be completed
# from the ID token alone. An email Google has already verified that
# matches an existing customer logs straight in; a genuinely new shopper is
# asked for their phone number first, same as they'd need to give it at
# checkout anyway.


class GoogleLoginIn(BaseModel):
    id_token: str
    guest_session_token: str | None = None


class GoogleSignupRequiredOut(BaseModel):
    """No existing account matches this Google account's email — the
    frontend collects a phone number and calls the /complete endpoint with
    this token rather than resubmitting the ID token (already consumed)."""

    signup_token: str
    email: str
    name: str | None = None


class GoogleCompleteSignupIn(BaseModel):
    signup_token: str
    phone: str = Field(..., min_length=10, max_length=20)
    guest_session_token: str | None = None


class CustomerRefreshIn(BaseModel):
    refresh_token: str


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str | None
    phone: str
    email: str | None
    avatar_url: str | None
    is_guest: bool
    is_verified: bool
    preferred_language: str
    marketing_consent: bool
    wallet_balance: float
    created_at: datetime


class ProfileUpdateIn(BaseModel):
    name: str | None = None
    email: EmailStr | None = None
    preferred_language: str | None = Field(default=None, pattern="^(en|ta)$")


class MarketingConsentIn(BaseModel):
    opted_in: bool


# --- Address book (Module 2.5) --------------------------------------------


class AddressIn(BaseModel):
    label: str = "Home"
    line1: str
    line2: str | None = None
    landmark: str | None = None
    city: str
    state: str
    pincode: str = Field(..., min_length=6, max_length=6)
    is_default: bool = False


class AddressUpdateIn(BaseModel):
    label: str | None = None
    line1: str | None = None
    line2: str | None = None
    landmark: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = Field(default=None, min_length=6, max_length=6)
    is_default: bool | None = None


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    label: str
    line1: str
    line2: str | None
    landmark: str | None
    city: str
    state: str
    pincode: str
    is_default: bool


# --- Customer List & History (Module 11.1, admin) --------------------------


class CustomerAdminListItemOut(BaseModel):
    id: str
    name: str | None
    phone: str
    email: str | None
    is_guest: bool
    is_verified: bool
    wallet_balance: float
    created_at: datetime
    order_count: int
    lifetime_value: float


class CustomerAdminListOut(BaseModel):
    items: list[CustomerAdminListItemOut]
    total: int
    limit: int
    offset: int


class CustomerOrderSummaryOut(BaseModel):
    id: str
    status: str
    total: float
    source: str
    created_at: datetime


class CustomerAdminDetailOut(BaseModel):
    id: str
    name: str | None
    phone: str
    email: str | None
    is_guest: bool
    is_verified: bool
    wallet_balance: float
    created_at: datetime
    order_count: int
    lifetime_value: float
    orders: list[CustomerOrderSummaryOut]
