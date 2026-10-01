"""Customer identity: OTP login, guest identity, email+password alt login,
Google Sign-In (F18).

Ref: Master Plan WP03-T12/T13/T14 — OTP-4-min-3-per-10-min rate limiting,
equivalent tokens from either login path, and guest-phone reuse (IDN-1,
IDN-3).
"""
import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import cast

from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from jwt import PyJWTError as JWTError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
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
from app.modules.customers.models import Address, Customer, OTPVerification
from app.modules.customers.schemas import AddressIn, AddressUpdateIn
from app.modules.orders.models import Order, OrderStatus

settings = get_settings()

_OTP_RATE_PREFIX = "otp_rate:"
_MAX_VERIFY_ATTEMPTS = 5
_GOOGLE_SIGNUP_PREFIX = "google_signup:"
_GOOGLE_SIGNUP_TTL_SECONDS = 600  # 10 minutes to type in a phone number
_LOGIN_RATE_PREFIX = "login_rate:"

_PHONE_NON_ASCII_DIGITS_RE = re.compile(r"[^0-9]")


def normalize_phone(phone: str) -> str:
    """Canonicalizes to E.164 (+91XXXXXXXXXX) — the format every other
    `Customer.phone` in this codebase already assumes (WhatsApp
    notification calls, the marketing/wishlist test fixtures, ...).

    A pentest pass proved that without this, "+919000000501",
    "919000000501", "9000000501", and even "+919000000501" with a stray
    leading/trailing space — all the same real WhatsApp recipient — were
    treated as unrelated strings: separate OTP rate-limit budgets for the
    same number (a spam vector against a third party's real phone), and
    separate Customer rows for the same real person, defeating the
    "a verified OTP claims your guest order history" design this module
    documents elsewhere (IDN-1/IDN-3). Called at every entry point that
    receives a raw phone string before it touches Redis or the DB.

    A follow-up pass then found the first fix's own bug: `\\D` runs in
    Python 3's default unicode mode, so it does NOT strip unicode decimal
    digits (Arabic-Indic ٩٠٠٠٠٠٠٥٠١, Bengali ৯০০০০০০৫০১, ...) — each
    unicode spelling of the same number normalized to a *different*
    string, reopening the exact rate-limit-bypass/identity-fragmentation
    bug this function exists to close. Matching `[^0-9]` (an explicit
    ASCII class, not unicode-aware `\\D`) instead means every non-ASCII-
    digit input collapses to the same non-deliverable value rather than
    silently minting its own distinct "phone number".
    """
    digits = _PHONE_NON_ASCII_DIGITS_RE.sub("", phone)
    if len(digits) == 10:
        digits = "91" + digits
    return f"+{digits}"


def _hash_otp(otp: str, phone: str) -> str:
    # Salted with phone so two identical OTPs for different numbers never
    # collide in storage.
    return hashlib.sha256(f"{phone}:{otp}".encode()).hexdigest()


def _check_and_bump_rate_limit(phone: str) -> None:
    """Max OTP_MAX_PER_PHONE_PER_WINDOW requests per phone per
    OTP_RATE_LIMIT_WINDOW_SECONDS, enforced atomically in Redis."""
    count = bump_and_check(_OTP_RATE_PREFIX, phone, window_seconds=settings.OTP_RATE_LIMIT_WINDOW_SECONDS)
    if count > settings.OTP_MAX_PER_PHONE_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many OTP requests for this number. Please try again later.",
        )


def request_otp(db: Session, *, phone: str) -> str:
    """Generates and stores an OTP, returns the plaintext OTP for the caller
    to hand to the WhatsApp/SMS send task (never returned in the API
    response body)."""
    phone = normalize_phone(phone)
    _check_and_bump_rate_limit(phone)

    otp = f"{secrets.randbelow(10 ** settings.OTP_LENGTH):0{settings.OTP_LENGTH}d}"
    record = OTPVerification(
        phone=phone,
        otp_hash=_hash_otp(otp, phone),
        expires_at=utcnow() + timedelta(seconds=settings.OTP_EXPIRE_SECONDS),
    )
    db.add(record)
    db.commit()
    return otp


def _get_or_create_customer(db: Session, *, phone: str, mark_verified: bool) -> Customer:
    """Repeat requests for the same phone number reuse the same customer
    row — this is IDN-1/IDN-3: a guest who later OTP-verifies "claims" their
    existing order history rather than getting a second, disconnected row."""
    customer = db.execute(select(Customer).where(Customer.phone == phone)).scalar_one_or_none()
    if customer is None:
        customer = Customer(
            phone=phone, is_guest=not mark_verified, is_verified=mark_verified,
            phone_verified_at=utcnow() if mark_verified else None,
        )
        db.add(customer)
    else:
        if mark_verified and not customer.is_verified:
            customer.is_verified = True
            customer.is_guest = False
        # Set independently of `is_verified` above: a customer who
        # registered by email/password (is_verified already True, no
        # phone check) and later actually OTP-verifies the same phone
        # here wouldn't otherwise ever pick up `phone_verified_at`.
        if mark_verified and customer.phone_verified_at is None:
            customer.phone_verified_at = utcnow()
    db.commit()
    db.refresh(customer)
    return customer


def get_or_create_guest_customer(db: Session, *, phone: str, name: str | None = None) -> Customer:
    """Used by guest checkout (Module 2.3 / WP05) and manual order
    creation (Module 11.2 / WP14) — never marks verified. `name` is only
    applied when the customer has none yet: staff keying in a phone order
    usually know the caller's name, but it must never silently overwrite
    a name an existing customer already set for themselves."""
    phone = normalize_phone(phone)
    customer = _get_or_create_customer(db, phone=phone, mark_verified=False)
    if name and not customer.name:
        customer.name = name
        db.commit()
        db.refresh(customer)
    return customer


_OTP_VERIFY_FAIL_PREFIX = "otp_verify_fail:"


def _consume_otp(db: Session, *, phone: str, otp: str) -> None:
    """Checks a phone's newest unconsumed OTP and consumes it, raising if it
    is missing, expired, wrong, or the phone has exhausted its guessing
    budget. Shared by OTP login and Google sign-up completion — both must
    prove control of the phone the same way.

    Two limits apply to wrong guesses: `_MAX_VERIFY_ATTEMPTS` per code, and
    a longer-horizon per-phone cap — a pentest pass found requesting a fresh
    code re-armed the per-code budget, so the real ceiling was roughly
    (codes per window x attempts per code) guesses every 10 minutes with no
    limit over a longer period."""
    phone = normalize_phone(phone)
    r = get_redis()
    fail_key = f"{_OTP_VERIFY_FAIL_PREFIX}{phone}"
    failed = int(cast(str | None, r.get(fail_key)) or 0)
    if failed >= settings.OTP_MAX_FAILED_VERIFY_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many incorrect attempts. Please try again later."
        )
    stmt = (
        select(OTPVerification)
        .where(OTPVerification.phone == phone, OTPVerification.consumed.is_(False))
        .order_by(OTPVerification.created_at.desc())
    )
    record = db.execute(stmt).scalars().first()
    if record is None or record.expires_at < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OTP expired or not found. Please request a new one.")
    if record.attempts >= _MAX_VERIFY_ATTEMPTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many incorrect attempts. Request a new OTP.")

    record.attempts += 1
    if record.otp_hash != _hash_otp(otp, phone):
        db.commit()
        bump_and_check(_OTP_VERIFY_FAIL_PREFIX, phone, window_seconds=settings.OTP_VERIFY_FAIL_WINDOW_SECONDS)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect OTP")

    record.consumed = True
    db.commit()
    r.delete(fail_key)


def verify_otp(db: Session, *, phone: str, otp: str) -> Customer:
    phone = normalize_phone(phone)
    _consume_otp(db, phone=phone, otp=otp)
    return _get_or_create_customer(db, phone=phone, mark_verified=True)


_REGISTER_RATE_PREFIX = "register_rate:"


def check_register_rate_limit(ip: str | None) -> None:
    """Per-IP cap on registration attempts. `register_email_password`'s 409
    on an existing email/phone is an account-enumeration oracle; a fully
    non-enumerable flow would need email/phone verification before any
    response, which is a UX change. Capping attempts per IP makes bulk
    harvesting impractical while keeping the immediate, clear error a
    genuine shopper needs."""
    if ip is None:
        return
    count = bump_and_check(
        _REGISTER_RATE_PREFIX, ip, window_seconds=settings.REGISTER_RATE_LIMIT_WINDOW_SECONDS
    )
    if count > settings.REGISTER_MAX_PER_IP_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many registration attempts. Please try again later.")


def register_email_password(db: Session, *, name: str, email: str, phone: str, password: str) -> Customer:
    phone = normalize_phone(phone)
    existing = db.execute(
        select(Customer).where((Customer.email == email) | (Customer.phone == phone))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email or phone already exists")
    customer = Customer(
        name=name,
        email=email,
        phone=phone,
        password_hash=hash_password(password),
        is_guest=False,
        is_verified=True,
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


def _check_and_bump_login_rate_limit(email: str) -> None:
    """Max LOGIN_MAX_ATTEMPTS_PER_WINDOW attempts per email per
    LOGIN_RATE_LIMIT_WINDOW_SECONDS, enforced atomically in Redis — same
    shape as `_check_and_bump_rate_limit` for OTP requests. A pentest
    pass found this path had no throttle at all: 15 wrong passwords in a
    row against a real account, all cleanly rejected with no lockout."""
    count = bump_and_check(
        _LOGIN_RATE_PREFIX, email.lower(), window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
    )
    if count > settings.LOGIN_MAX_ATTEMPTS_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many login attempts. Please try again later.",
        )


def authenticate_email_password(db: Session, *, email: str, password: str) -> Customer:
    _check_and_bump_login_rate_limit(email)
    customer = db.execute(select(Customer).where(Customer.email == email)).scalar_one_or_none()
    if customer is None or not customer.password_hash or not verify_password(password, customer.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    # A successful login clears the budget — the limit exists to stop
    # guessing, not to lock out a real user who logs in from several
    # devices/sessions within the same window.
    get_redis().delete(f"{_LOGIN_RATE_PREFIX}{email.lower()}")
    return customer


def update_profile(db: Session, customer: Customer, data: dict) -> Customer:
    """A pentest pass found `PATCH /me` wrote straight through to
    `db.commit()` with no duplicate-email check — setting your own email
    to one already registered to another customer hit the unique
    constraint and crashed with a raw 500 instead of a clean 409."""
    new_email = data.get("email")
    if new_email and new_email != customer.email:
        existing = db.execute(
            select(Customer).where(Customer.email == new_email, Customer.id != customer.id)
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    for field, value in data.items():
        setattr(customer, field, value)
    db.commit()
    db.refresh(customer)
    return customer


def refresh_customer_tokens(db: Session, *, refresh_token: str) -> tuple[str, str]:
    """A pentest pass found customer refresh tokens never rotated and could
    not be revoked: this issued a new pair but left the presented refresh
    token valid for its full 30 days, and no customer logout existed at
    all, so a leaked token could not be killed early. Mirrors the staff
    flow (staff/service.py::refresh_staff_tokens): a blacklisted refresh
    token is refused with the same 401 as an invalid one, and every
    successful refresh spends the presented token (single-use rotation)."""
    try:
        decoded = decode_token(refresh_token, audience=TokenAudience.CUSTOMER)
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token") from None
    if decoded.token_type != TokenType.REFRESH:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a refresh token")
    if is_blacklisted(decoded.jti):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
    customer = db.get(Customer, decoded.sub)
    if customer is None or not customer.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Customer not found or inactive")
    ttl = decoded.exp - int(datetime.now(UTC).timestamp())
    blacklist_jti(decoded.jti, max(ttl, 0))
    return issue_customer_tokens(customer)


def logout_customer(
    *, access_jti: str | None, access_exp: int | None, refresh_jti: str | None, refresh_exp: int | None
) -> None:
    now = int(datetime.now(UTC).timestamp())
    if access_jti is not None and access_exp is not None:
        blacklist_jti(access_jti, max(access_exp - now, 0))
    if refresh_jti is not None and refresh_exp is not None:
        blacklist_jti(refresh_jti, max(refresh_exp - now, 0))


def issue_customer_tokens(customer: Customer) -> tuple[str, str]:
    """Both the OTP path and the email+password path call this same
    function — the tokens they produce are equivalent in every respect."""
    access = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    refresh = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.REFRESH)
    return access, refresh


# --- Google Sign-In (F18) ---------------------------------------------------


def _verify_google_id_token(id_token_str: str) -> dict:
    """Verifies the token's signature, audience and expiry against
    Google's own published certs (a real network call — no local secret
    to fake this with, same trust model as Razorpay's payment signature
    verification)."""
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google Sign-In is not configured")
    try:
        payload = google_id_token.verify_oauth2_token(
            id_token_str, google_requests.Request(), settings.GOOGLE_CLIENT_ID
        )
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired Google sign-in token") from None
    if not payload.get("email") or not payload.get("email_verified", False):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google account has no verified email")
    return payload


def google_login(db: Session, *, id_token_str: str) -> Customer | dict:
    """An email Google has already verified and that matches an existing
    customer logs straight in. Otherwise returns a signup-required dict
    (not a Customer) — `customers.phone` is real, NOT NULL and unique
    (WhatsApp notifications depend on it), and Google never hands back a
    phone number, so a brand-new account can't be created from the ID
    token alone; see `complete_google_signup`."""
    payload = _verify_google_id_token(id_token_str)
    email = payload["email"]
    customer = db.execute(select(Customer).where(Customer.email == email)).scalar_one_or_none()
    if customer is not None:
        return customer

    signup_token = secrets.token_urlsafe(32)
    get_redis().setex(
        f"{_GOOGLE_SIGNUP_PREFIX}{signup_token}",
        _GOOGLE_SIGNUP_TTL_SECONDS,
        json.dumps({"email": email, "name": payload.get("name")}),
    )
    return {"signup_token": signup_token, "email": email, "name": payload.get("name")}


def complete_google_signup(db: Session, *, signup_token: str, phone: str, otp: str) -> Customer:
    """The email/name came from a Google-verified token, not this request,
    so they're read back from what `google_login` stashed under the
    (single-use) signup_token rather than trusted from the client here.

    A pentest pass found the *phone* was trusted just as blindly: a Google
    account could be completed with any number, and if a guest/WhatsApp
    customer row already existed for it, the Google email was attached to
    that row and marked verified — handing the caller that customer's order
    history, saved addresses and wallet balance without ever proving they
    control the phone. A brand-new row for an unproven number was nearly as
    bad (the real owner's later OTP login would land in the squatter's
    account). Completing sign-up now requires the OTP sent to that number,
    the same proof OTP login demands. The signup token is only spent once
    the OTP is right, so a mistyped code doesn't force a fresh Google
    sign-in."""
    r = get_redis()
    key = f"{_GOOGLE_SIGNUP_PREFIX}{signup_token}"
    raw = r.get(key)
    if raw is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This sign-up has expired. Please try Google Sign-In again."
        )
    phone = normalize_phone(phone)
    _consume_otp(db, phone=phone, otp=otp)
    if r.delete(key) != 1:
        # A concurrent completion with the same token got here first.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This sign-up has expired. Please try Google Sign-In again."
        )
    data = json.loads(cast(str, raw))
    email, name = data["email"], data.get("name")

    # A guest row may already exist for this phone (checkout, WhatsApp
    # signup) — claim it, same principle as `_get_or_create_customer` for
    # OTP, rather than fail on the unique constraint or fork a second
    # identity for the same person.
    existing_by_phone = db.execute(select(Customer).where(Customer.phone == phone)).scalar_one_or_none()
    if existing_by_phone is not None:
        if existing_by_phone.email and existing_by_phone.email != email:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "This phone number is already linked to a different account"
            )
        existing_by_phone.email = existing_by_phone.email or email
        existing_by_phone.name = existing_by_phone.name or name
        existing_by_phone.is_verified = True
        existing_by_phone.is_guest = False
        db.commit()
        db.refresh(existing_by_phone)
        return existing_by_phone

    if db.execute(select(Customer).where(Customer.email == email)).scalar_one_or_none() is not None:
        # Raced with another registration for this email between the
        # /oauth/google call and this one.
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    customer = Customer(name=name, email=email, phone=phone, is_guest=False, is_verified=True)
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


# --- Address book (Module 2.5) ---------------------------------------------


def _clear_other_defaults(db: Session, customer_id: str, *, except_id: str | None = None) -> None:
    stmt = select(Address).where(Address.customer_id == customer_id, Address.is_default.is_(True))
    for addr in db.execute(stmt).scalars().all():
        if addr.id != except_id:
            addr.is_default = False


def list_addresses(db: Session, customer_id: str) -> list[Address]:
    stmt = select(Address).where(Address.customer_id == customer_id).order_by(Address.created_at)
    return list(db.execute(stmt).scalars().all())


def create_address(db: Session, customer_id: str, payload: AddressIn) -> Address:
    existing_count = db.execute(
        select(Address).where(Address.customer_id == customer_id)
    ).scalars().all()
    is_default = payload.is_default or not existing_count  # first address is always default
    address = Address(customer_id=customer_id, **{**payload.model_dump(), "is_default": is_default})
    if is_default:
        _clear_other_defaults(db, customer_id)
    db.add(address)
    db.commit()
    db.refresh(address)
    return address


def update_address(db: Session, customer_id: str, address_id: str, payload: AddressUpdateIn) -> Address:
    address = db.get(Address, address_id)
    if address is None or address.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Address not found")
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(address, field, value)
    if data.get("is_default"):
        _clear_other_defaults(db, customer_id, except_id=address.id)
    db.commit()
    db.refresh(address)
    return address


def delete_address(db: Session, customer_id: str, address_id: str) -> None:
    address = db.get(Address, address_id)
    if address is None or address.customer_id != customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Address not found")
    was_default = address.is_default
    db.delete(address)
    db.flush()
    if was_default:
        remaining = db.execute(
            select(Address).where(Address.customer_id == customer_id).order_by(Address.created_at)
        ).scalars().first()
        if remaining is not None:
            remaining.is_default = True
    db.commit()


def get_default_address(db: Session, customer_id: str) -> Address | None:
    stmt = select(Address).where(Address.customer_id == customer_id, Address.is_default.is_(True))
    return db.execute(stmt).scalar_one_or_none()


# --- Customer List & History (Module 11.1, admin) --------------------------
#
# "customers + orders join for 11.1 — lifetime value is an aggregation, no
# new table needed" (spec's own Technical Implementation note). Lifetime
# value excludes CANCELLED orders (no money ever moved on those) but is
# otherwise a simple sum of order totals, not a net-of-refunds figure —
# computing the latter would mean pulling in payments/wallet_ledger data
# per order for a "customer list" screen; flagging the simplification
# rather than quietly picking a more elaborate definition.


def _customer_order_stats(db: Session, customer_id: str) -> tuple[int, float]:
    order_count = db.execute(
        select(func.count()).select_from(Order).where(Order.customer_id == customer_id)
    ).scalar_one()
    lifetime_value = db.execute(
        select(func.coalesce(func.sum(Order.total), 0)).where(
            Order.customer_id == customer_id, Order.status != OrderStatus.CANCELLED
        )
    ).scalar_one()
    return order_count, float(lifetime_value)


def list_customers_admin(
    db: Session, *, search: str | None, limit: int, offset: int
) -> tuple[list[dict], int]:
    stmt = select(Customer)
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(Customer.name.ilike(pattern), Customer.phone.ilike(pattern), Customer.email.ilike(pattern))
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    stmt = stmt.order_by(Customer.created_at.desc()).limit(limit).offset(offset)
    customers = db.execute(stmt).scalars().all()

    rows = []
    for customer in customers:
        order_count, lifetime_value = _customer_order_stats(db, customer.id)
        rows.append({"customer": customer, "order_count": order_count, "lifetime_value": lifetime_value})
    return rows, total


def get_customer_admin_detail(db: Session, customer_id: str) -> dict:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")
    orders = db.execute(
        select(Order).where(Order.customer_id == customer_id).order_by(Order.created_at.desc())
    ).scalars().all()
    lifetime_value = sum(float(o.total) for o in orders if o.status != OrderStatus.CANCELLED)
    return {"customer": customer, "orders": orders, "order_count": len(orders), "lifetime_value": lifetime_value}
