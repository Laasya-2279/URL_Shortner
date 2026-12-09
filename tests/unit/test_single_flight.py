import threading
import time

import pytest

from app.core.cache import get_or_load
from tests.fakes import FakeCache


def test_concurrent_misses_load_once():
    cache = FakeCache()
    calls = []

    def loader():
        calls.append(1)
        time.sleep(0.1)
        return "https://example.com/x", None

    results = []

    def worker():
        results.append(get_or_load(cache, "hot", loader, single_flight=True))

    threads = [threading.Thread(target=worker) for _ in range(30)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(calls) == 1  # one database load for 30 concurrent misses
    assert results == ["https://example.com/x"] * 30


def test_without_single_flight_every_miss_loads():
    cache = FakeCache()
    calls = []
    barrier = threading.Barrier(10)

    def loader():
        calls.append(1)
        time.sleep(0.05)
        return "https://example.com/x", None

    def worker():
        barrier.wait()
        get_or_load(cache, "hot", loader, single_flight=False)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) > 1  # the stampede this feature prevents


def test_failed_load_is_not_cached_and_releases_lock():
    cache = FakeCache()

    def bad_loader():
        raise KeyError("missing")

    with pytest.raises(KeyError):
        get_or_load(cache, "nope", bad_loader)
    assert cache.get_url("nope") is None
    assert not cache.is_locked("nope")  # lock released even though the load failed


def test_waiter_falls_back_to_loader_if_cache_never_fills():
    cache = FakeCache()
    cache.locks["slow"] = "someone-else"  # a lock holder that never fills the cache
    start = time.monotonic()
    value = get_or_load(cache, "slow", lambda: ("https://example.com/y", None))
    assert value == "https://example.com/y"
    assert time.monotonic() - start < 2  # bounded wait, then the DB fallback
