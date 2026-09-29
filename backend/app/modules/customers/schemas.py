from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OTPRequestIn(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)


class OTPVerifyIn(BaseModel):
    # Same bound as OTPRequestIn.phone — the two used to be inconsistent
    # (this one was an unconstrained `str`), which was harmless today
    # only because this value never reaches an INSERT, but there's no
    # reason for the two request/verify halves of the same flow to
    # accept different input shapes.
    phone: str = Field(..., min_length=10, max_length=20)
    otp: str = Field(..., max_length=20)
    guest_session_token: str | None = None  # merges that guest cart into the account cart (IDN-2)


class EmailLoginIn(BaseModel):
    email: EmailStr
    password: str
    guest_session_token: str | None = None


class EmailRegisterIn(BaseModel):
    # `max_length` mirrors the customers table's column widths — without
    # it, an over-length value bypasses Pydantic and hits the DB's own
    # length constraint, surfacing as a raw 500 instead of a clean 422
    # (a real pentest finding).
    name: str = Field(..., max_length=200)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=20)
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
    # The code sent to `phone` (POST /customers/otp/request) — proves the
    # caller controls the number before it is attached to this Google account.
    otp: str = Field(..., min_length=4, max_length=10)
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
    # `max_length` mirrors the addresses table's column widths (models.py)
    # — without it, an over-length value bypasses Pydantic and crashes
    # with a raw 500 at the DB's own length constraint instead of a clean
    # 422 (a real pentest finding).
    label: str = Field("Home", max_length=50)
    line1: str = Field(..., max_length=300)
    line2: str | None = Field(None, max_length=300)
    landmark: str | None = Field(None, max_length=200)
    city: str = Field(..., max_length=100)
    state: str = Field(..., max_length=100)
    pincode: str = Field(..., min_length=6, max_length=6)
    is_default: bool = False


class AddressUpdateIn(BaseModel):
    label: str | None = Field(None, max_length=50)
    line1: str | None = Field(None, max_length=300)
    line2: str | None = Field(None, max_length=300)
    landmark: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=100)
    state: str | None = Field(None, max_length=100)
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
