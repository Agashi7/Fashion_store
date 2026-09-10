from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OTPRequestIn(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)


class OTPVerifyIn(BaseModel):
    phone: str
    otp: str


class EmailLoginIn(BaseModel):
    email: EmailStr
    password: str


class EmailRegisterIn(BaseModel):
    name: str
    email: EmailStr
    phone: str
    password: str = Field(..., min_length=8)


class CustomerTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class CustomerRefreshIn(BaseModel):
    refresh_token: str


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str | None
    phone: str
    email: str | None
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
    marketing_consent: bool | None = None
