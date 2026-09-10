"""Customer identity: OTP login, guest identity, email+password alt login.

Ref: Master Plan WP03-T12/T13/T14 — OTP-4-min-3-per-10-min rate limiting,
equivalent tokens from either login path, and guest-phone reuse (IDN-1,
IDN-3).
"""
import hashlib
import secrets
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.security import TokenAudience, TokenType, create_token, hash_password, verify_password
from app.core.time import utcnow
from app.modules.customers.models import Address, Customer, OTPVerification
from app.modules.customers.schemas import AddressIn, AddressUpdateIn

settings = get_settings()

_OTP_RATE_PREFIX = "otp_rate:"
_MAX_VERIFY_ATTEMPTS = 5


def _hash_otp(otp: str, phone: str) -> str:
    # Salted with phone so two identical OTPs for different numbers never
    # collide in storage.
    return hashlib.sha256(f"{phone}:{otp}".encode()).hexdigest()


def _check_and_bump_rate_limit(phone: str) -> None:
    """Max OTP_MAX_PER_PHONE_PER_WINDOW requests per phone per
    OTP_RATE_LIMIT_WINDOW_SECONDS, enforced atomically in Redis."""
    r = get_redis()
    key = f"{_OTP_RATE_PREFIX}{phone}"
    count = r.incr(key)
    if count == 1:
        r.expire(key, settings.OTP_RATE_LIMIT_WINDOW_SECONDS)
    if count > settings.OTP_MAX_PER_PHONE_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many OTP requests for this number. Please try again later.",
        )


def request_otp(db: Session, *, phone: str) -> str:
    """Generates and stores an OTP, returns the plaintext OTP for the caller
    to hand to the WhatsApp/SMS send task (never returned in the API
    response body)."""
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
        customer = Customer(phone=phone, is_guest=not mark_verified, is_verified=mark_verified)
        db.add(customer)
    elif mark_verified and not customer.is_verified:
        customer.is_verified = True
        customer.is_guest = False
    db.commit()
    db.refresh(customer)
    return customer


def get_or_create_guest_customer(db: Session, *, phone: str) -> Customer:
    """Used by guest checkout (Module 2.3 / WP05) — never marks verified."""
    return _get_or_create_customer(db, phone=phone, mark_verified=False)


def verify_otp(db: Session, *, phone: str, otp: str) -> Customer:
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
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect OTP")

    record.consumed = True
    db.commit()
    return _get_or_create_customer(db, phone=phone, mark_verified=True)


def register_email_password(db: Session, *, name: str, email: str, phone: str, password: str) -> Customer:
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


def authenticate_email_password(db: Session, *, email: str, password: str) -> Customer:
    customer = db.execute(select(Customer).where(Customer.email == email)).scalar_one_or_none()
    if customer is None or not customer.password_hash or not verify_password(password, customer.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    return customer


def issue_customer_tokens(customer: Customer) -> tuple[str, str]:
    """Both the OTP path and the email+password path call this same
    function — the tokens they produce are equivalent in every respect."""
    access = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    refresh = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.REFRESH)
    return access, refresh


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
