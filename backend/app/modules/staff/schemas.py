from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.staff.models import StaffRole


class StaffLoginRequest(BaseModel):
    identifier: str = Field(..., description="Staff phone number or email")
    password: str


class StaffTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class StaffRefreshRequest(BaseModel):
    refresh_token: str


class StaffCreateRequest(BaseModel):
    # `max_length` mirrors the `Staff` columns' own widths (String(200)/
    # String(20)/String(255)) — a pentest pass found none of these were
    # bounded here, so a value too long for the column crashed the
    # request with a raw 500 from Postgres instead of a clean 422.
    name: str = Field(..., max_length=200)
    phone: str = Field(..., max_length=20)
    email: EmailStr | None = Field(default=None, max_length=255)
    password: str = Field(..., min_length=8)
    role: StaffRole


class StaffUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = Field(default=None, max_length=255)
    role: StaffRole | None = None
    is_active: bool | None = None


class StaffPasswordChangeRequest(BaseModel):
    """Self-service: any authenticated staff member changing their own
    password, proving they still know the current one."""
    current_password: str
    new_password: str = Field(..., min_length=8)


class StaffPasswordResetRequest(BaseModel):
    """Owner-only: sets someone else's password without needing to know
    the old one — e.g. after a leaked-credential report, or onboarding
    a new hire with a temporary password."""
    new_password: str = Field(..., min_length=8)


class StaffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    phone: str
    email: str | None
    role: StaffRole
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime
