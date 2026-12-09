from datetime import datetime, timedelta, timezone

from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.cache import NO_LOCK, CircuitBreaker, RedisCache


class DownRedis:
    """Every call fails, like an unreachable Redis. Counts how often it was called."""

    def __init__(self):
        self.calls = 0

    def _fail(self, *a, **k):
        self.calls += 1
        raise RedisConnectionError("down")

    get = setex = delete = set = eval = exists = _fail


class SpyRedis:
    def __init__(self):
        self.calls = []
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def setex(self, key, ttl, value):
        self.calls.append((key, ttl, value))
        self.data[key] = value

    def delete(self, key):
        self.data.pop(key, None)

    def set(self, key, value, nx=False, px=None):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    def eval(self, script, numkeys, key, token):
        if self.data.get(key) == token:
            del self.data[key]
            return 1
        return 0

    def exists(self, key):
        return 1 if key in self.data else 0


def test_redis_down_fails_open():
    cache = RedisCache(DownRedis(), default_ttl=60)
    assert cache.get_url("abc") is None  # treated as a miss, no exception
    cache.set_url("abc", "https://example.com")  # ignored
    cache.delete("abc")  # ignored


def test_ttl_is_capped_by_link_expiry():
    spy = SpyRedis()
    cache = RedisCache(spy, default_ttl=3600)
    cache.set_url("abc", "https://example.com", datetime.now(timezone.utc) + timedelta(seconds=120))
    key, ttl, value = spy.calls[0]
    assert key == "url:abc" and value == "https://example.com"
    assert 100 <= ttl <= 120


def test_default_ttl_when_no_expiry():
    spy = SpyRedis()
    RedisCache(spy, default_ttl=3600).set_url("abc", "https://example.com")
    assert spy.calls[0][1] == 3600


def test_already_expired_not_cached():
    spy = SpyRedis()
    RedisCache(spy, default_ttl=3600).set_url(
        "abc", "https://example.com", datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    assert spy.calls == []


# --- circuit breaker ---

class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_breaker_opens_after_threshold_and_skips_calls():
    down = DownRedis()
    clock = Clock()
    cache = RedisCache(down, 60, CircuitBreaker(failure_threshold=3, cooldown=5, clock=clock))
    for _ in range(3):
        cache.get_url("a")
    assert down.calls == 3 and cache.breaker.is_open
    for _ in range(100):
        cache.get_url("a")
        cache.set_url("a", "https://x.example")
    assert down.calls == 3  # open circuit: Redis is not touched at all


def test_breaker_probes_after_cooldown_and_recloses_on_success():
    clock = Clock()
    cache = RedisCache(DownRedis(), 60, CircuitBreaker(failure_threshold=2, cooldown=5, clock=clock))
    cache.get_url("a")
    cache.get_url("a")
    assert cache.breaker.is_open

    cache.client = SpyRedis()  # Redis comes back
    assert cache.get_url("a") is None  # still inside the cooldown: skipped
    clock.t = 6.0
    cache.get_url("a")  # the probe goes through and succeeds
    assert not cache.breaker.is_open


def test_breaker_stays_open_if_probe_fails():
    down = DownRedis()
    clock = Clock()
    cache = RedisCache(down, 60, CircuitBreaker(failure_threshold=2, cooldown=5, clock=clock))
    cache.get_url("a")
    cache.get_url("a")
    clock.t = 6.0
    cache.get_url("a")  # probe, fails
    assert cache.breaker.is_open
    before = down.calls
    cache.get_url("a")  # blocked again for another cooldown
    assert down.calls == before


# --- locks ---

def test_lock_acquire_release_roundtrip():
    cache = RedisCache(SpyRedis(), 60)
    token = cache.acquire_lock("abc")
    assert token and token != NO_LOCK
    assert cache.acquire_lock("abc") is None  # held by someone else
    assert cache.is_locked("abc")
    cache.release_lock("abc", "wrong-token")  # only the owner can release
    assert cache.is_locked("abc")
    cache.release_lock("abc", token)
    assert not cache.is_locked("abc")


def test_lock_fails_open_when_redis_down():
    cache = RedisCache(DownRedis(), 60)
    assert cache.acquire_lock("abc") == NO_LOCK
    cache.release_lock("abc", NO_LOCK)  # no error
    assert cache.is_locked("abc") is False
