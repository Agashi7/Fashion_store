"""Customer auth (OTP + email/password) and profile.

Route group: `(shop)/account/` (Reconciled Spec Frontend route table) —
Module 5.
"""
import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db, require_any_staff
from app.core.auth_cookies import (
    access_cookie,
    clear_session_cookies,
    enforce_csrf,
    refresh_cookie,
    set_session_cookies,
    wants_cookie_mode,
)
from app.core.logging import get_logger
from app.core.media import upload_image
from app.core.rate_limit import client_ip
from app.core.security import TokenAudience, decode_token
from app.core.time import utcnow
from app.modules.cart import service as cart_service
from app.modules.customers import service
from app.modules.customers.models import Customer
from app.modules.customers.schemas import (
    AddressIn,
    AddressOut,
    AddressUpdateIn,
    CustomerAdminDetailOut,
    CustomerAdminListItemOut,
    CustomerAdminListOut,
    CustomerOrderSummaryOut,
    CustomerOut,
    CustomerRefreshIn,
    CustomerTokenResponse,
    EmailLoginIn,
    EmailRegisterIn,
    GoogleCompleteSignupIn,
    GoogleLoginIn,
    GoogleSignupRequiredOut,
    MarketingConsentIn,
    OTPRequestIn,
    OTPVerifyIn,
    ProfileUpdateIn,
)
from app.tasks.notification_tasks import send_whatsapp_template

router = APIRouter(prefix="/customers", tags=["customers"])
_logout_bearer = HTTPBearer(auto_error=False)


def _tokens(request: Request, response: Response, access: str, refresh: str) -> CustomerTokenResponse:
    """Cookie mode (F78): the browser gets httpOnly cookies and never sees the
    tokens; every other caller gets them in the body as before."""
    if wants_cookie_mode(request):
        set_session_cookies(response, TokenAudience.CUSTOMER, access, refresh)
        return CustomerTokenResponse(access_token="", refresh_token="")
    return CustomerTokenResponse(access_token=access, refresh_token=refresh)
logger = get_logger(__name__)

# A pentest pass found the avatar upload had no content-type or size
# check before reading the whole body into memory — DoS-shaped, not
# exploited, but worth closing cheaply. 5MB comfortably fits a phone
# photo; `file.read(n)` reads at most n+1 bytes rather than the whole
# upload, so an oversized file never gets fully buffered just to reject it.
_MAX_AVATAR_SIZE_BYTES = 5 * 1024 * 1024


def _hash_phone_for_log(phone: str) -> str:
    """Same reasoning as staff/service.py's identifier hash — an enqueue-
    failure log line is not a place a real phone number should ever
    appear in plaintext (app logs are outside anything account deletion
    can redact)."""
    return hashlib.sha256(phone.encode()).hexdigest()


@router.post("/otp/request", status_code=status.HTTP_204_NO_CONTENT)
def otp_request(payload: OTPRequestIn, db: Session = Depends(get_db)) -> None:
    otp = service.request_otp(db, phone=payload.phone)
    # A pentest pass found this sent to the caller's raw `payload.phone`
    # instead of the canonicalized number `request_otp` itself just
    # generated and stored the OTP hash against — a shopper typing
    # "98765 43210" (a stray space, no country code) had their code
    # posted to that exact literal string, not the real
    # +919876543210 WhatsApp recipient `normalize_phone` exists
    # specifically to resolve every such variant down to. Confirmed live:
    # the send and its own WhatsAppLog row both carried the untouched
    # input. `normalize_phone` is idempotent on an already-canonical
    # number, so this is safe to call again even though `request_otp`
    # already normalized internally.
    normalized_phone = service.normalize_phone(payload.phone)
    # Fire-and-forget via Celery — an OTP send failure must never block the
    # request/response cycle (same principle as order notifications). A
    # pentest pass found this wasn't actually guarded: a broker outage
    # (Redis down, a network blip) raised straight out of `.delay()`,
    # into a caller for whom the OTP row was already saved and the rate
    # limit already spent — surfacing as a 500 for a request that had, in
    # every way that matters, already succeeded.
    try:
        send_whatsapp_template.delay(to=normalized_phone, template_name="otp_code", params={"otp": otp})
    except Exception:
        logger.exception("otp_whatsapp_enqueue_failed", extra={"phone_hash": _hash_phone_for_log(normalized_phone)})


@router.post("/otp/verify", response_model=CustomerTokenResponse)
def otp_verify(
    payload: OTPVerifyIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> CustomerTokenResponse:
    customer = service.verify_otp(db, phone=payload.phone, otp=payload.otp)
    cart_service.merge_guest_cart_into_account(db, customer=customer, guest_session_token=payload.guest_session_token)
    access, refresh = service.issue_customer_tokens(customer)
    return _tokens(request, response, access, refresh)


@router.post("/register", response_model=CustomerTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: EmailRegisterIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> CustomerTokenResponse:
    service.check_register_rate_limit(client_ip(request))
    customer = service.register_email_password(
        db, name=payload.name, email=payload.email, phone=payload.phone, password=payload.password
    )
    access, refresh = service.issue_customer_tokens(customer)
    return _tokens(request, response, access, refresh)


@router.post("/login", response_model=CustomerTokenResponse)
def login(
    payload: EmailLoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> CustomerTokenResponse:
    customer = service.authenticate_email_password(db, email=payload.email, password=payload.password)
    cart_service.merge_guest_cart_into_account(db, customer=customer, guest_session_token=payload.guest_session_token)
    access, refresh = service.issue_customer_tokens(customer)
    return _tokens(request, response, access, refresh)


@router.post(
    "/oauth/google",
    response_model=CustomerTokenResponse | GoogleSignupRequiredOut,
    responses={200: {"description": "Logged in, or a signup_token if no account matched"}},
)
def oauth_google(
    payload: GoogleLoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> CustomerTokenResponse | GoogleSignupRequiredOut:
    result = service.google_login(db, id_token_str=payload.id_token)
    if isinstance(result, Customer):
        cart_service.merge_guest_cart_into_account(
            db, customer=result, guest_session_token=payload.guest_session_token
        )
        access, refresh = service.issue_customer_tokens(result)
        return _tokens(request, response, access, refresh)
    return GoogleSignupRequiredOut(**result)


@router.post("/oauth/google/complete", response_model=CustomerTokenResponse, status_code=status.HTTP_201_CREATED)
def oauth_google_complete(
    payload: GoogleCompleteSignupIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> CustomerTokenResponse:
    customer = service.complete_google_signup(
        db, signup_token=payload.signup_token, phone=payload.phone, otp=payload.otp
    )
    cart_service.merge_guest_cart_into_account(db, customer=customer, guest_session_token=payload.guest_session_token)
    access, refresh = service.issue_customer_tokens(customer)
    return _tokens(request, response, access, refresh)


@router.post("/token/refresh", response_model=CustomerTokenResponse)
def refresh_token(
    request: Request, response: Response, payload: CustomerRefreshIn | None = None, db: Session = Depends(get_db)
) -> CustomerTokenResponse | JSONResponse:
    """Body token (API clients) or, in cookie mode, the httpOnly refresh cookie.
    A failed cookie refresh also clears the session cookies so the browser
    stops presenting a dead session."""
    presented: str | None
    if payload is not None:
        presented = payload.refresh_token
    else:
        presented = refresh_cookie(request, TokenAudience.CUSTOMER)
        enforce_csrf(request)
    if presented is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        access, refresh = service.refresh_customer_tokens(db, refresh_token=presented)
    except HTTPException as exc:
        if payload is None:
            failure = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
            clear_session_cookies(failure, TokenAudience.CUSTOMER)
            return failure
        raise
    return _tokens(request, response, access, refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    payload: CustomerRefreshIn | None = None,
    creds: HTTPAuthorizationCredentials | None = Depends(_logout_bearer),
) -> None:
    """Revokes the presented access token and, when supplied, its refresh
    token — until now a customer's only "logout" was deleting local
    storage, leaving a copied token valid for its full lifetime. In cookie
    mode both tokens come from the cookies, and the cookies are cleared even
    if the tokens turn out to be dead already."""
    from_cookie = creds is None and access_cookie(request, TokenAudience.CUSTOMER) is not None
    refresh_raw = payload.refresh_token if payload is not None and payload.refresh_token else None
    if creds is None:
        access_raw = access_cookie(request, TokenAudience.CUSTOMER)
        if access_raw is None and refresh_cookie(request, TokenAudience.CUSTOMER) is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
        enforce_csrf(request)
        refresh_raw = refresh_raw or refresh_cookie(request, TokenAudience.CUSTOMER)
        from_cookie = True
    else:
        access_raw = creds.credentials
    access = None
    if access_raw is not None:
        try:
            access = decode_token(access_raw, audience=TokenAudience.CUSTOMER)
        except JWTError:
            if not from_cookie:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from None
    refresh_jti, refresh_exp = None, None
    if refresh_raw:
        try:
            refresh_decoded = decode_token(refresh_raw, audience=TokenAudience.CUSTOMER)
            refresh_jti, refresh_exp = refresh_decoded.jti, refresh_decoded.exp
        except JWTError:
            pass  # already-invalid refresh tokens need no blacklisting
    service.logout_customer(
        access_jti=access.jti if access else None,
        access_exp=access.exp if access else None,
        refresh_jti=refresh_jti,
        refresh_exp=refresh_exp,
    )
    if from_cookie:
        clear_session_cookies(response, TokenAudience.CUSTOMER)


@router.get("/me", response_model=CustomerOut)
def me(customer: Customer = Depends(get_current_customer)) -> Customer:
    return customer


@router.patch("/me", response_model=CustomerOut)
def update_profile(
    payload: ProfileUpdateIn,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Customer:
    return service.update_profile(db, customer, payload.model_dump(exclude_unset=True))


@router.post("/me/avatar", response_model=CustomerOut)
async def upload_avatar(
    file: UploadFile = File(...),
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Customer:
    """F17 — same Cloudinary wrapper the product image editor already
    uses (app/core/media.py), scoped to this customer's own folder so
    one shopper's upload can never collide with or overwrite another's."""
    if file.content_type is None or not file.content_type.startswith("image/"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File must be an image")
    contents = await file.read(_MAX_AVATAR_SIZE_BYTES + 1)
    if len(contents) > _MAX_AVATAR_SIZE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image must be 5MB or smaller")
    customer.avatar_url = upload_image(contents, folder=f"customers/{customer.id}/avatar")
    db.commit()
    db.refresh(customer)
    return customer


@router.delete("/me/avatar", response_model=CustomerOut)
def remove_avatar(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)) -> Customer:
    customer.avatar_url = None
    db.commit()
    db.refresh(customer)
    return customer


@router.post("/me/marketing-consent", response_model=CustomerOut)
def set_marketing_consent(
    payload: MarketingConsentIn,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Customer:
    """Module 7.3 — a dedicated action, deliberately not a field on the
    generic `PATCH /me` profile form: the DPDP Act's explicit-consent
    principle argues against a shopper's marketing opt-in changing as a
    side effect of, say, updating their name. Works both directions —
    capture (opted_in=True) and withdrawal (opted_in=False) are the same
    endpoint, matching Module 7.3's "opt-in state ... can be withdrawn
    later"."""
    customer.marketing_consent = payload.opted_in
    customer.consent_updated_at = utcnow()
    db.commit()
    db.refresh(customer)
    return customer


# --- Address book (Module 2.5) ---------------------------------------------


@router.get("/me/addresses", response_model=list[AddressOut])
def list_addresses(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)) -> list:
    return service.list_addresses(db, customer.id)


@router.post("/me/addresses", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
def create_address(
    payload: AddressIn, customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
):
    return service.create_address(db, customer.id, payload)


@router.patch("/me/addresses/{address_id}", response_model=AddressOut)
def update_address(
    address_id: str,
    payload: AddressUpdateIn,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    return service.update_address(db, customer.id, address_id, payload)


@router.delete("/me/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(
    address_id: str, customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
) -> None:
    service.delete_address(db, customer.id, address_id)


# --- Customer List & History (Module 11.1, admin) ---------------------------


def _list_item_out(row: dict) -> CustomerAdminListItemOut:
    customer: Customer = row["customer"]
    return CustomerAdminListItemOut(
        id=customer.id, name=customer.name, phone=customer.phone, email=customer.email,
        is_guest=customer.is_guest, is_verified=customer.is_verified,
        wallet_balance=float(customer.wallet_balance), created_at=customer.created_at,
        order_count=row["order_count"], lifetime_value=row["lifetime_value"],
    )


@router.get("/admin", response_model=CustomerAdminListOut, dependencies=[Depends(require_any_staff)])
def admin_list_customers(
    db: Session = Depends(get_db),
    search: str | None = Query(default=None, description="Matches name, phone, or email"),
    # `ge=1` — without it, `limit=-1` passed validation and hit
    # Postgres's own `LIMIT -1` as a raw, unhandled 500 (a real pentest
    # finding; the same missing floor already fixed on the products
    # module's list endpoints).
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> CustomerAdminListOut:
    rows, total = service.list_customers_admin(db, search=search, limit=limit, offset=offset)
    return CustomerAdminListOut(items=[_list_item_out(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/admin/{customer_id}", response_model=CustomerAdminDetailOut, dependencies=[Depends(require_any_staff)])
def admin_get_customer(customer_id: str, db: Session = Depends(get_db)) -> CustomerAdminDetailOut:
    row = service.get_customer_admin_detail(db, customer_id)
    customer: Customer = row["customer"]
    return CustomerAdminDetailOut(
        id=customer.id, name=customer.name, phone=customer.phone, email=customer.email,
        is_guest=customer.is_guest, is_verified=customer.is_verified,
        wallet_balance=float(customer.wallet_balance), created_at=customer.created_at,
        order_count=row["order_count"], lifetime_value=row["lifetime_value"],
        orders=[
            CustomerOrderSummaryOut(
                id=o.id, status=o.status.value, total=float(o.total), source=o.source.value, created_at=o.created_at
            )
            for o in row["orders"]
        ],
    )
