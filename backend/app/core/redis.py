"""Shared Redis client — cache, OTP rate limiting, and the session/refresh
token blacklist all use this one client (Reconciled Spec "Redis Usage").
"""
from functools import lru_cache

import redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> redis.Redis:
    settings = get_settings()
    return redis.from_url(
        settings.REDIS_URL, decode_responses=True,
        socket_connect_timeout=2, socket_timeout=2, health_check_interval=30,
    )
