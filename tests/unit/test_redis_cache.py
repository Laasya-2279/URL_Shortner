from datetime import datetime, timedelta, timezone

from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.cache import RedisCache


class DownRedis:
    """Every call fails, like a Redis server that is unreachable."""

    def get(self, *a, **k):
        raise RedisConnectionError("down")

    setex = delete = get


class SpyRedis:
    def __init__(self):
        self.calls = []

    def get(self, key):
        return None

    def setex(self, key, ttl, value):
        self.calls.append((key, ttl, value))

    def delete(self, key):
        pass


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
