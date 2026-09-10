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
    name: str
    phone: str
    email: EmailStr | None = None
    password: str = Field(..., min_length=8)
    role: StaffRole


class StaffUpdateRequest(BaseModel):
    name: str | None = None
    email: EmailStr | None = None
    role: StaffRole | None = None
    is_active: bool | None = None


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
