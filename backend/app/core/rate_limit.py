"""Shared abuse-guard primitives for public, unauthenticated write
endpoints (OTP request, staff login, contact form, analytics ping).

Extracted from analytics/service.py + analytics/router.py so a new
caller reuses the already-fixed atomic counter and IP-extraction logic
instead of carrying its own copy — this exact duplication is what let
the contact form (cms/service.py) keep the plain INCR-then-EXPIRE race
analytics had already fixed for itself.
"""
from typing import cast

from fastapi import Request

from app.core.redis import get_redis


def bump_and_check(prefix: str, key: str, *, window_seconds: int) -> int:
    """Returns the post-increment count for `prefix + key` within the
    current window. Uses `SET ... NX EX` to create the counter *with*
    its expiry in one atomic step before the first `INCR` — plain
    `INCR` then `EXPIRE` leaves a window where a crash between the two
    calls leaves the counter permanently without a TTL, locking that key
    out forever.
    """
    r = get_redis()
    redis_key = f"{prefix}{key}"
    r.set(redis_key, 0, nx=True, ex=window_seconds)
    return cast(int, r.incr(redis_key))


def client_ip(request: Request) -> str | None:
    """Best-effort — every IP-keyed rate limit in this app is defense-in-
    depth, not a security boundary, so trusting a same-shape-as-everyone-
    else X-Forwarded-For header behind a reverse proxy is an acceptable
    trade for actually working in that deployment shape; falls back to
    the direct connection otherwise."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None
