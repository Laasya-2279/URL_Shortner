"""Read-through URL cache on Redis.

Design rules (ADR-002):
- Only active, non-expired links are cached; value is the long URL string.
- TTL is min(default TTL, time until the link expires), so a cached entry never outlives the link.
- Fail-open: any Redis error is logged and treated as a miss, so redirects keep working
  from PostgreSQL when Redis is down.
- Delete/disable invalidates the key.
"""
import logging
from datetime import datetime, timezone
from functools import lru_cache

import redis
from redis.exceptions import RedisError

from app.core.config import settings

log = logging.getLogger("cache")


def _key(code: str) -> str:
    return f"url:{code}"


class RedisCache:
    def __init__(self, client, default_ttl: int):
        self.client = client
        self.default_ttl = default_ttl

    def get_url(self, code: str) -> str | None:
        try:
            return self.client.get(_key(code))
        except RedisError as e:
            log.warning("cache get failed (treating as miss): %s", e)
            return None

    def set_url(self, code: str, long_url: str, expires_at: datetime | None = None) -> None:
        ttl = self.default_ttl
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            remaining = int((expires_at - datetime.now(timezone.utc)).total_seconds())
            if remaining <= 0:
                return
            ttl = min(ttl, remaining)
        try:
            self.client.setex(_key(code), ttl, long_url)
        except RedisError as e:
            log.warning("cache set failed (ignored): %s", e)

    def delete(self, code: str) -> None:
        try:
            self.client.delete(_key(code))
        except RedisError as e:
            log.warning("cache delete failed (ignored): %s", e)


class NullCache:
    """Cache that never stores anything. Used to benchmark the no-cache baseline."""

    def get_url(self, code: str) -> str | None:
        return None

    def set_url(self, code: str, long_url: str, expires_at: datetime | None = None) -> None:
        pass

    def delete(self, code: str) -> None:
        pass


@lru_cache
def get_cache():
    if not settings.cache_enabled:
        return NullCache()
    client = redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=settings.redis_timeout_seconds,
        socket_connect_timeout=settings.redis_timeout_seconds,
    )
    return RedisCache(client, settings.cache_ttl_seconds)
