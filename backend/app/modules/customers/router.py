"""Customer auth (OTP + email/password) and profile.

Route group: `(shop)/account/` (Reconciled Spec Frontend route table) —
Module 5.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from jose import JWTError
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.core.security import TokenAudience, TokenType, decode_token
from app.core.time import utcnow
from app.modules.customers import service
from app.modules.customers.models import Customer
from app.modules.customers.schemas import (
    CustomerOut,
    CustomerRefreshIn,
    CustomerTokenResponse,
    EmailLoginIn,
    EmailRegisterIn,
    OTPRequestIn,
    OTPVerifyIn,
    ProfileUpdateIn,
)
from app.tasks.notification_tasks import send_whatsapp_template

router = APIRouter(prefix="/customers", tags=["customers"])


@router.post("/otp/request", status_code=status.HTTP_204_NO_CONTENT)
def otp_request(payload: OTPRequestIn, db: Session = Depends(get_db)) -> None:
    otp = service.request_otp(db, phone=payload.phone)
    # Fire-and-forget via Celery — an OTP send failure must never block the
    # request/response cycle (same principle as order notifications).
    send_whatsapp_template.delay(to=payload.phone, template_name="otp_code", params={"otp": otp})


@router.post("/otp/verify", response_model=CustomerTokenResponse)
def otp_verify(payload: OTPVerifyIn, db: Session = Depends(get_db)) -> CustomerTokenResponse:
    customer = service.verify_otp(db, phone=payload.phone, otp=payload.otp)
    access, refresh = service.issue_customer_tokens(customer)
    return CustomerTokenResponse(access_token=access, refresh_token=refresh)


@router.post("/register", response_model=CustomerTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: EmailRegisterIn, db: Session = Depends(get_db)) -> CustomerTokenResponse:
    customer = service.register_email_password(
        db, name=payload.name, email=payload.email, phone=payload.phone, password=payload.password
    )
    access, refresh = service.issue_customer_tokens(customer)
    return CustomerTokenResponse(access_token=access, refresh_token=refresh)


@router.post("/login", response_model=CustomerTokenResponse)
def login(payload: EmailLoginIn, db: Session = Depends(get_db)) -> CustomerTokenResponse:
    customer = service.authenticate_email_password(db, email=payload.email, password=payload.password)
    access, refresh = service.issue_customer_tokens(customer)
    return CustomerTokenResponse(access_token=access, refresh_token=refresh)


@router.post("/token/refresh", response_model=CustomerTokenResponse)
def refresh_token(payload: CustomerRefreshIn, db: Session = Depends(get_db)) -> CustomerTokenResponse:
    try:
        decoded = decode_token(payload.refresh_token, audience=TokenAudience.CUSTOMER)
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token") from None
    if decoded.token_type != TokenType.REFRESH:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a refresh token")
    customer = db.get(Customer, decoded.sub)
    if customer is None or not customer.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Customer not found or inactive")
    access, refresh = service.issue_customer_tokens(customer)
    return CustomerTokenResponse(access_token=access, refresh_token=refresh)


@router.get("/me", response_model=CustomerOut)
def me(customer: Customer = Depends(get_current_customer)) -> Customer:
    return customer


@router.patch("/me", response_model=CustomerOut)
def update_profile(
    payload: ProfileUpdateIn,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Customer:
    data = payload.model_dump(exclude_unset=True)
    if "marketing_consent" in data:
        data["consent_updated_at"] = utcnow()
    for field, value in data.items():
        setattr(customer, field, value)
    db.commit()
    db.refresh(customer)
    return customer
