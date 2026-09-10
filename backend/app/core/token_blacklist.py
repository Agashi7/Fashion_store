"""Refresh-token / session blacklist, backed by Redis.

Covers both customer and staff sessions (Reconciled Spec, Redis Usage) —
used for logout and force-logout. Keyed by JWT `jti` so a blacklisted token
is rejected even if it hasn't expired yet.
"""
from app.core.redis import get_redis

_PREFIX = "blacklist:jti:"


def blacklist_jti(jti: str, ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    get_redis().set(f"{_PREFIX}{jti}", "1", ex=ttl_seconds)


def is_blacklisted(jti: str) -> bool:
    return get_redis().exists(f"{_PREFIX}{jti}") == 1
