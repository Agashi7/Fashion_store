"""Shared FastAPI dependencies: DB session, current-customer, current-staff,
and the deny-by-default role guard.

Ref: Master Plan WP03-T09/T10 — "An unannotated admin route returns 403, not
200" (RBAC-1) means every admin router must depend on `require_role(...)`
explicitly; there is deliberately no wildcard "is this an admin path" check
that could silently cover a route someone forgot to annotate.
"""
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.core.auth_cookies import access_cookie, enforce_csrf
from app.core.security import DecodedToken, TokenAudience, TokenType, decode_token
from app.core.token_blacklist import is_blacklisted
from app.db.session import get_db
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole

__all__ = ["get_db"]

_customer_bearer = HTTPBearer(auto_error=False)
_staff_bearer = HTTPBearer(auto_error=False)


def _decode_or_401(
    request: Request, creds: HTTPAuthorizationCredentials | None, audience: TokenAudience
) -> DecodedToken:
    """Authenticates by `Authorization: Bearer` when present, otherwise by the
    httpOnly session cookie (F78). Only the cookie path needs CSRF defence —
    a script that can set the Authorization header already holds the token."""
    raw: str | None
    if creds is not None:
        raw = creds.credentials
    else:
        raw = access_cookie(request, audience)
        if raw is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
        enforce_csrf(request)
    try:
        token = decode_token(raw, audience=audience)
    except JWTError:
        # Deliberately identical error for "wrong audience" and "malformed/
        # expired" — never leak which one it was (RBAC-4 surface).
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from None
    if token.token_type != TokenType.ACCESS:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not an access token")
    if is_blacklisted(token.jti):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token has been revoked")
    return token


def get_current_customer(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_customer_bearer),
    db: Session = Depends(get_db),
) -> Customer:
    token = _decode_or_401(request, creds, TokenAudience.CUSTOMER)
    customer = db.get(Customer, token.sub)
    if customer is None or not customer.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Customer not found or inactive")
    return customer


def get_optional_customer(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_customer_bearer),
    db: Session = Depends(get_db),
) -> Customer | None:
    """For guest-checkout-capable endpoints: a valid customer token attaches
    the account, but its absence is not an error (Module 2.3). A cookie that
    fails CSRF or validation is treated as no session at all — a forged
    cross-site write therefore acts as an anonymous guest, never as the victim."""
    if creds is None and access_cookie(request, TokenAudience.CUSTOMER) is None:
        return None
    try:
        return get_current_customer(request, creds, db)
    except HTTPException:
        return None


def get_current_staff(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_staff_bearer),
    db: Session = Depends(get_db),
) -> Staff:
    token = _decode_or_401(request, creds, TokenAudience.STAFF)
    staff = db.get(Staff, token.sub)
    if staff is None or not staff.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Staff not found or inactive")
    return staff


def require_role(*allowed_roles: StaffRole) -> Callable[[Staff], Staff]:
    """Deny-by-default role guard. Every admin route must depend on this
    explicitly and name its allowed role(s) — there is no default-allow
    path (RBAC-1)."""
    if not allowed_roles:
        raise ValueError("require_role() must be called with at least one role")

    def _dependency(staff: Staff = Depends(get_current_staff)) -> Staff:
        if staff.role not in allowed_roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role for this action")
        return staff

    return _dependency


require_owner = require_role(StaffRole.OWNER)
require_any_staff = require_role(StaffRole.OWNER, StaffRole.STAFF)
