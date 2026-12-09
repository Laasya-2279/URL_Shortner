"""Read-through URL cache on Redis, with a circuit breaker and single-flight loading.

Rules (see docs/decisions ADR-002 and ADR-006):
- Only active, non-expired links are cached; the value is the long URL string.
- TTL = min(default TTL, time until the link expires).
- Fail-open: a Redis error is treated as a miss. After N consecutive failures a circuit
  breaker opens and Redis is skipped entirely for a cooldown period, so a hung Redis does
  not add its timeout to every request.
- Single-flight: when a key is missing, one request loads it from the database while the
  others wait briefly for the cache to fill (Redis lock, so it works across worker processes).
"""
import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Callable

import redis
from redis.exceptions import RedisError

from app.core.config import settings

log = logging.getLogger("cache")

_FAILED = object()
NO_LOCK = "no-lock"  # returned when Redis is unavailable: proceed without a lock (fail-open)
LOCK_TTL_MS = 3000
LOCK_WAIT_SECONDS = 0.5
LOCK_POLL_SECONDS = 0.01
_RELEASE_LUA = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)


def _key(code: str) -> str:
    return f"url:{code}"


def _lock_key(code: str) -> str:
    return f"lock:url:{code}"


class CircuitBreaker:
    """Opens after `failure_threshold` consecutive failures; lets one probe through every
    `cooldown` seconds while open. A success closes it again."""

    def __init__(self, failure_threshold: int = 3, cooldown: float = 5.0, clock=time.monotonic):
        self.failure_threshold = failure_threshold
        self.cooldown = cooldown
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        return self._opened_at is not None

    def allow(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return True
            now = self._clock()
            if now - self._opened_at >= self.cooldown:
                self._opened_at = now  # half-open: this caller is the probe, others wait again
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                if self._opened_at is None:
                    log.warning("circuit breaker OPEN after %d failures", self._failures)
                self._opened_at = self._clock()


class RedisCache:
    def __init__(self, client, default_ttl: int, breaker: CircuitBreaker | None = None):
        self.client = client
        self.default_ttl = default_ttl
        self.breaker = breaker or CircuitBreaker(
            settings.breaker_failure_threshold, settings.breaker_cooldown_seconds
        )

    def _call(self, op: Callable, default=None):
        if not self.breaker.allow():
            return default
        try:
            result = op()
        except RedisError as e:
            self.breaker.record_failure()
            log.warning("redis call failed (fail-open): %s", e)
            return default
        self.breaker.record_success()
        return result

    def get_url(self, code: str) -> str | None:
        return self._call(lambda: self.client.get(_key(code)))

    def set_url(self, code: str, long_url: str, expires_at: datetime | None = None) -> None:
        ttl = self.default_ttl
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            remaining = int((expires_at - datetime.now(timezone.utc)).total_seconds())
            if remaining <= 0:
                return
            ttl = min(ttl, remaining)
        self._call(lambda: self.client.setex(_key(code), ttl, long_url))

    def delete(self, code: str) -> None:
        self._call(lambda: self.client.delete(_key(code)))

    # --- single-flight lock helpers ---
    def acquire_lock(self, code: str) -> str | None:
        """Token if we hold the lock, None if someone else does, NO_LOCK if Redis is down."""
        token = secrets.token_hex(8)
        ok = self._call(
            lambda: self.client.set(_lock_key(code), token, nx=True, px=LOCK_TTL_MS),
            default=_FAILED,
        )
        if ok is _FAILED:
            return NO_LOCK
        return token if ok else None

    def release_lock(self, code: str, token: str) -> None:
        if token == NO_LOCK:
            return
        self._call(lambda: self.client.eval(_RELEASE_LUA, 1, _lock_key(code), token))

    def is_locked(self, code: str) -> bool:
        return bool(self._call(lambda: self.client.exists(_lock_key(code)), default=0))


class NullCache:
    """Cache that never stores anything. Used to benchmark the no-cache baseline."""

    def get_url(self, code: str) -> str | None:
        return None

    def set_url(self, code: str, long_url: str, expires_at: datetime | None = None) -> None:
        pass

    def delete(self, code: str) -> None:
        pass

    def acquire_lock(self, code: str) -> str | None:
        return NO_LOCK

    def release_lock(self, code: str, token: str) -> None:
        pass

    def is_locked(self, code: str) -> bool:
        return False


def get_or_load(cache, code: str, loader: Callable[[], tuple], single_flight: bool = True) -> str:
    """Return the long URL for `code`, loading it with `loader()` on a miss.

    `loader` returns (long_url, expires_at) or raises (for example HTTPException 404/410).
    Failed loads are never cached.
    """
    value = cache.get_url(code)
    if value is not None:
        return value

    if not single_flight:
        long_url, expires_at = loader()
        cache.set_url(code, long_url, expires_at)
        return long_url

    token = cache.acquire_lock(code)
    if token is not None:
        try:
            value = cache.get_url(code)  # someone may have filled it while we were acquiring
            if value is not None:
                return value
            long_url, expires_at = loader()
            cache.set_url(code, long_url, expires_at)
            return long_url
        finally:
            cache.release_lock(code, token)

    # Another request is loading this key: wait briefly for the cache to fill.
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(LOCK_POLL_SECONDS)
        value = cache.get_url(code)
        if value is not None:
            return value
        if not cache.is_locked(code):
            break  # the loader finished (or failed); stop waiting
    long_url, expires_at = loader()  # fall back to the database ourselves
    cache.set_url(code, long_url, expires_at)
    return long_url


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
