"""Listing-page cache helpers.

Ref: Master Plan WP04-T18 done-when — "cache invalidates on product
update." Rather than pattern-scanning and deleting every cached listing key
on every product write (expensive, and easy to miss a key shape), every PLP
cache key includes a `products` version counter; bumping the counter on any
product mutation makes every previously-cached PLP page miss on its next
read, without deleting anything.
"""
import json
from typing import Any

from app.core.redis import get_redis

_VERSION_KEY = "cache_version:products"
LISTING_CACHE_TTL_SECONDS = 60


def get_products_cache_version() -> int:
    value = get_redis().get(_VERSION_KEY)
    return int(value) if value is not None else 0


def bump_products_cache_version() -> None:
    get_redis().incr(_VERSION_KEY)


def cache_get_json(key: str) -> Any | None:
    raw = get_redis().get(key)
    return json.loads(raw) if raw is not None else None


def cache_set_json(key: str, value: Any, *, ttl_seconds: int) -> None:
    get_redis().set(key, json.dumps(value), ex=ttl_seconds)
