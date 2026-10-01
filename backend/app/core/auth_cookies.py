"""Cookie-based sessions for the browser frontend (F78).

Until now the storefront kept both JWTs in `localStorage`, readable by any
script that ever runs on the page. In *cookie mode* the browser instead gets:

- an httpOnly access-token cookie (path `/`),
- an httpOnly refresh-token cookie scoped to the auth endpoints only, so it is
  never sent with page navigations or ordinary API calls,
- a plain `…_auth=1` indicator cookie. It is not a credential — it only lets
  the UI (and server rendering) know a session probably exists.

Cookie mode is opt-in per request with `X-Auth-Mode: cookie`, which the web
frontend always sends. Without it the token endpoints behave exactly as
before (tokens in the JSON body, `Authorization: Bearer` on later calls), so
scripts, tests and any non-browser client are untouched.

CSRF: a cookie is sent by the browser automatically, so a request that
authenticates *by cookie* and changes state must prove it came from our own
frontend: a custom header (cross-site pages cannot add one without a CORS
preflight, which only configured origins pass) and, when the browser states
one, an `Origin`/`Referer` on the configured allow-list. Requests that carry
an `Authorization` header are not cookie-authenticated and need neither.
"""
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response, status

from app.core.config import get_settings
from app.core.security import TokenAudience

COOKIE_MODE_HEADER = "x-auth-mode"
CSRF_HEADER = "x-csrf-protection"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True)
class SessionCookies:
    access: str
    refresh: str
    indicator: str
    refresh_path: str


CUSTOMER_COOKIES = SessionCookies("fs_customer_at", "fs_customer_rt", "fs_customer_auth", "/api/v1/customers")
STAFF_COOKIES = SessionCookies("fs_staff_at", "fs_staff_rt", "fs_staff_auth", "/api/v1/staff/auth")


def cookies_for(audience: TokenAudience) -> SessionCookies:
    return CUSTOMER_COOKIES if audience == TokenAudience.CUSTOMER else STAFF_COOKIES


def wants_cookie_mode(request: Request) -> bool:
    return request.headers.get(COOKIE_MODE_HEADER, "").lower() == "cookie"


def _secure() -> bool:
    return get_settings().ENVIRONMENT in ("staging", "production")


def set_session_cookies(response: Response, audience: TokenAudience, access: str, refresh: str) -> None:
    settings = get_settings()
    names = cookies_for(audience)
    secure = _secure()
    refresh_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    response.set_cookie(
        names.access, access, max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/", httponly=True, secure=secure, samesite="lax",
    )
    response.set_cookie(
        names.refresh, refresh, max_age=refresh_age,
        path=names.refresh_path, httponly=True, secure=secure, samesite="lax",
    )
    response.set_cookie(
        names.indicator, "1", max_age=refresh_age, path="/", httponly=False, secure=secure, samesite="lax",
    )


def clear_session_cookies(response: Response, audience: TokenAudience) -> None:
    names = cookies_for(audience)
    secure = _secure()
    response.delete_cookie(names.access, path="/", httponly=True, secure=secure, samesite="lax")
    response.delete_cookie(names.refresh, path=names.refresh_path, httponly=True, secure=secure, samesite="lax")
    response.delete_cookie(names.indicator, path="/", secure=secure, samesite="lax")


def access_cookie(request: Request, audience: TokenAudience) -> str | None:
    return request.cookies.get(cookies_for(audience).access) or None


def refresh_cookie(request: Request, audience: TokenAudience) -> str | None:
    return request.cookies.get(cookies_for(audience).refresh) or None


def _allowed_origins() -> set[str]:
    configured = {str(o).rstrip("/") for o in get_settings().CORS_ORIGINS}
    return configured or {"http://localhost:3000"}


def enforce_csrf(request: Request) -> None:
    """Call only when the request authenticated by cookie. No-op for safe methods."""
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF protection header")
    origin = request.headers.get("origin")
    if origin is None:
        referer = request.headers.get("referer")
        if referer:
            parts = urlsplit(referer)
            origin = f"{parts.scheme}://{parts.netloc}"
    # Browsers always state an Origin or Referer on cross-site writes; a
    # same-site fetch sends Origin too. Neither present is not a browser.
    if origin is None or origin.rstrip("/") not in _allowed_origins():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-site request refused")
