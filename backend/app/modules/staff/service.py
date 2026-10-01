import hashlib
from datetime import UTC, datetime

from fastapi import HTTPException, status
from jwt import PyJWTError as JWTError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.rate_limit import bump_and_check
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
from app.modules.audit.service import record_audit
from app.modules.customers.service import normalize_phone
from app.modules.staff.models import Staff, StaffRole
from app.modules.staff.schemas import StaffCreateRequest, StaffUpdateRequest

settings = get_settings()
logger = get_logger(__name__)

# A pentest pass found an unknown login identifier returned faster than
# a known one with a wrong password — `verify_password` (a deliberately
# slow bcrypt comparison) only ever ran when a matching `Staff` row was
# found, so the response-time gap alone let an attacker enumerate real
# staff phones/emails without ever needing a correct password. Running
# `verify_password` against *some* hash even when no row matches (see
# `authenticate_staff`) closes the gap without touching real credential
# data. Computed once at import time, not embedded as a literal, so it's
# a real bcrypt hash of an unguessable-but-irrelevant string, not a
# hardcoded value that could be mistaken for a real password's hash.
_TIMING_GUARD_HASH = hash_password("staff-login-timing-guard-3f2a9c")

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
    count = bump_and_check(
        _STAFF_LOGIN_RATE_PREFIX, identifier.strip().lower(), window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
    )
    if count > settings.LOGIN_MAX_ATTEMPTS_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many login attempts. Please try again later.",
        )


def authenticate_staff(
    db: Session, *, identifier: str, password: str, ip: str | None = None, user_agent: str | None = None
) -> Staff:
    _check_and_bump_staff_login_rate_limit(identifier)
    stmt = select(Staff).where(or_(Staff.phone == identifier, Staff.email == identifier))
    staff = db.execute(stmt).scalar_one_or_none()
    if staff is None:
        verify_password(password, _TIMING_GUARD_HASH)  # see _TIMING_GUARD_HASH's own comment
        # A pentest pass found this path left no record at all — an
        # attacker sweeping through phone/email guesses that never
        # matched a real account was invisible even to app logs.
        # record_audit needs a real staff_id (FK, NOT NULL) this attempt
        # never produced, so this goes to structured app logs instead —
        # hashed, since an identifier someone typed (possibly a real
        # customer's phone, guessed) has no business sitting in plaintext
        # log storage.
        logger.warning(
            "staff_login_failed_unknown_identifier",
            extra={"identifier_hash": hashlib.sha256(identifier.strip().lower().encode()).hexdigest(), "ip": ip, "user_agent": user_agent},
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if not staff.is_active or not verify_password(password, staff.password_hash):
        # A pentest pass found an inactive account's own login attempts
        # went unrecorded — the previous reasoning ("a permission gate,
        # not a credential guess") missed that a login attempt on a
        # deactivated account (a terminated employee, a suspended
        # account) is itself exactly the kind of thing this trail
        # exists to catch, wrong password or not.
        record_audit(
            db, staff=staff, action="staff.login_failed", entity_type="staff", entity_id=staff.id,
            after={"reason": "inactive_account" if not staff.is_active else "bad_password", "ip": ip, "user_agent": user_agent},
        )
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    # A successful login clears the budget — the limit exists to stop
    # guessing, not to lock out a real user logging in from several
    # devices/sessions within the same window (same reasoning as the
    # customer login rate limit this mirrors).
    get_redis().delete(f"{_STAFF_LOGIN_RATE_PREFIX}{identifier.strip().lower()}")
    staff.last_login_at = utcnow()
    # A pentest pass found no row here (success or failure) ever
    # recorded where the attempt came from — closed by threading the
    # request's own IP/user-agent through from the router.
    record_audit(
        db, staff=staff, action="staff.login_success", entity_type="staff", entity_id=staff.id,
        after={"ip": ip, "user_agent": user_agent},
    )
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


def logout_staff(
    *, access_jti: str | None, access_exp: int | None, refresh_jti: str | None, refresh_exp: int | None
) -> None:
    now = int(datetime.now(UTC).timestamp())
    if access_jti is not None and access_exp is not None:
        blacklist_jti(access_jti, max(access_exp - now, 0))
    if refresh_jti is not None and refresh_exp is not None:
        blacklist_jti(refresh_jti, max(refresh_exp - now, 0))


def create_staff(db: Session, payload: StaffCreateRequest) -> Staff:
    # A pentest pass found phone wasn't normalised the way
    # customers/service.py::normalize_phone already handles for
    # shoppers — "+91 9000000501" and "9000000501" counted as different
    # staff members, and duplicate-phone detection (below) could be
    # trivially dodged by formatting the same real number differently.
    phone = normalize_phone(payload.phone)
    existing = db.execute(select(Staff).where(Staff.phone == phone)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A staff member with this phone already exists")
    # A pentest pass found only phone was ever checked here — a
    # duplicate *email* hit the column's own unique constraint as a
    # raw, unhandled IntegrityError -> 500 instead of a clean 409.
    if payload.email is not None:
        existing_email = db.execute(select(Staff).where(Staff.email == payload.email)).scalar_one_or_none()
        if existing_email is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "A staff member with this email already exists")

    staff = Staff(
        name=payload.name,
        phone=phone,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    try:
        # The checks above are still the fast, common-case path — this
        # SAVEPOINT only matters for the race they can't close on their
        # own (two concurrent creates for the same phone/email). Same
        # pattern as wishlist/service.py::add_to_wishlist's own insert
        # race fix.
        with db.begin_nested():
            db.add(staff)
            db.flush()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A staff member with this phone or email already exists"
        ) from None
    return staff


def _would_remove_the_last_active_owner(db: Session, staff: Staff, data: dict) -> bool:
    """True if this update would take `staff` out of the active-Owner
    set (demoted away from OWNER, or deactivated) while they're
    currently the *only* active Owner. A pentest pass found nothing
    stopped an Owner demoting or deactivating themselves — or another
    Owner doing the same to the last other Owner — leaving the store
    with no one able to manage staff/settings short of a direct
    database edit."""
    losing_owner_status = staff.role == StaffRole.OWNER and staff.is_active and (
        ("role" in data and data["role"] != StaffRole.OWNER)
        or ("is_active" in data and data["is_active"] is False)
    )
    if not losing_owner_status:
        return False
    other_active_owners = db.execute(
        select(func.count()).select_from(Staff).where(
            Staff.role == StaffRole.OWNER, Staff.is_active.is_(True), Staff.id != staff.id
        )
    ).scalar_one()
    return other_active_owners == 0


def update_staff(db: Session, staff: Staff, payload: StaffUpdateRequest) -> Staff:
    data = payload.model_dump(exclude_unset=True)

    if _would_remove_the_last_active_owner(db, staff, data):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Cannot remove the last active Owner — promote another staff member to Owner first",
        )

    if "email" in data and data["email"] is not None and data["email"] != staff.email:
        # Same duplicate-email gap as create_staff, on the update path.
        existing_email = db.execute(
            select(Staff).where(Staff.email == data["email"], Staff.id != staff.id)
        ).scalar_one_or_none()
        if existing_email is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "A staff member with this email already exists")

    for field, value in data.items():
        setattr(staff, field, value)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "A staff member with this email already exists") from None
    return staff


def change_own_password(db: Session, staff: Staff, *, current_password: str, new_password: str) -> Staff:
    """Self-service — the caller must prove they still know the current
    password. A pentest pass found there was no way for a staff member
    to rotate their own password at all, so a leaked one had no fix
    short of the Owner deactivating the account.

    Does not commit — the caller (staff/router.py) pairs this with its
    own audit_log row (RBAC-3 pattern). A pentest pass found this was
    the one staff-mutating endpoint with no audit row at all: a
    hijacked session silently changing the password to lock the real
    owner of the account out left no trace."""
    if not verify_password(current_password, staff.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Current password is incorrect")
    staff.password_hash = hash_password(new_password)
    db.flush()
    db.refresh(staff)
    return staff


def reset_staff_password(db: Session, staff: Staff, *, new_password: str) -> Staff:
    """Owner-only — sets someone else's password with no proof of the
    old one, for a leaked-credential report or onboarding. Does not
    commit — the caller (staff/router.py) pairs this with its own
    audit_log row (RBAC-3 pattern)."""
    staff.password_hash = hash_password(new_password)
    db.flush()
    return staff
