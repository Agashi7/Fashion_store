from datetime import UTC, datetime

from fastapi import HTTPException, status
from jose import JWTError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import (
    TokenAudience,
    TokenType,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.core.time import utcnow
from app.core.token_blacklist import blacklist_jti
from app.modules.staff.models import Staff
from app.modules.staff.schemas import StaffCreateRequest, StaffUpdateRequest


def authenticate_staff(db: Session, *, identifier: str, password: str) -> Staff:
    stmt = select(Staff).where(or_(Staff.phone == identifier, Staff.email == identifier))
    staff = db.execute(stmt).scalar_one_or_none()
    if staff is None or not staff.is_active or not verify_password(password, staff.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    staff.last_login_at = utcnow()
    db.commit()
    db.refresh(staff)
    return staff


def issue_staff_tokens(staff: Staff) -> tuple[str, str]:
    access = create_token(
        subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=staff.role.value
    )
    refresh = create_token(
        subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.REFRESH, role=staff.role.value
    )
    return access, refresh


def refresh_staff_tokens(db: Session, *, refresh_token: str) -> tuple[str, str]:
    try:
        decoded = decode_token(refresh_token, audience=TokenAudience.STAFF)
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token") from None
    if decoded.token_type != TokenType.REFRESH:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a refresh token")
    staff = db.get(Staff, decoded.sub)
    if staff is None or not staff.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Staff not found or inactive")
    # Rotate: the old refresh token is single-use.
    ttl = decoded.exp - int(datetime.now(UTC).timestamp())
    blacklist_jti(decoded.jti, max(ttl, 0))
    return issue_staff_tokens(staff)


def logout_staff(*, access_jti: str, access_exp: int, refresh_jti: str | None, refresh_exp: int | None) -> None:
    now = int(datetime.now(UTC).timestamp())
    blacklist_jti(access_jti, max(access_exp - now, 0))
    if refresh_jti is not None and refresh_exp is not None:
        blacklist_jti(refresh_jti, max(refresh_exp - now, 0))


def create_staff(db: Session, payload: StaffCreateRequest) -> Staff:
    existing = db.execute(select(Staff).where(Staff.phone == payload.phone)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A staff member with this phone already exists")
    staff = Staff(
        name=payload.name,
        phone=payload.phone,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(staff)
    db.flush()
    return staff


def update_staff(db: Session, staff: Staff, payload: StaffUpdateRequest) -> Staff:
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(staff, field, value)
    db.flush()
    return staff
