from datetime import UTC, datetime

from fastapi import HTTPException, status
from jose import JWTError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.security import (
    TokenAudience,
    TokenType,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.core.time import utcnow
from app.core.token_blacklist import blacklist_jti, is_blacklisted
from app.modules.staff.models import Staff
from app.modules.staff.schemas import StaffCreateRequest, StaffUpdateRequest

settings = get_settings()

# A pentest pass found staff login — which protects the Owner account —
# had no throttle at all, unlike customer email/password login
# (customers/service.py::_check_and_bump_login_rate_limit, which this
# mirrors exactly). Reuses the same LOGIN_MAX_ATTEMPTS_PER_WINDOW/
# LOGIN_RATE_LIMIT_WINDOW_SECONDS settings — already audience-agnostic
# names — under a separate Redis key prefix, so a staff account's
# attempt budget is never shared with (or exhausted by) a customer
# guessing a login that happens to collide on the same string.
_STAFF_LOGIN_RATE_PREFIX = "staff_login_rate:"


def _check_and_bump_staff_login_rate_limit(identifier: str) -> None:
    r = get_redis()
    key = f"{_STAFF_LOGIN_RATE_PREFIX}{identifier.strip().lower()}"
    count = r.incr(key)
    if count == 1:
        r.expire(key, settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS)
    if count > settings.LOGIN_MAX_ATTEMPTS_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many login attempts. Please try again later.",
        )


def authenticate_staff(db: Session, *, identifier: str, password: str) -> Staff:
    _check_and_bump_staff_login_rate_limit(identifier)
    stmt = select(Staff).where(or_(Staff.phone == identifier, Staff.email == identifier))
    staff = db.execute(stmt).scalar_one_or_none()
    if staff is None or not staff.is_active or not verify_password(password, staff.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    # A successful login clears the budget — the limit exists to stop
    # guessing, not to lock out a real user logging in from several
    # devices/sessions within the same window (same reasoning as the
    # customer login rate limit this mirrors).
    get_redis().delete(f"{_STAFF_LOGIN_RATE_PREFIX}{identifier.strip().lower()}")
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
    if is_blacklisted(decoded.jti):
        # A pentest pass found this check never existed: logout (and
        # this function's own rotation, below) blacklist a refresh
        # token's jti, but nothing ever consulted that blacklist before
        # honoring an incoming refresh token — logging out never
        # actually ended a staff session, and a refresh token replayed
        # after its own rotation kept minting fresh token pairs
        # indefinitely. Same 401 shape as an invalid/expired token —
        # never reveal "this token was valid, but revoked" as a
        # distinct case.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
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
