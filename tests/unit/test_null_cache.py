from app.core.cache import NullCache


def test_null_cache_never_stores():
    c = NullCache()
    c.set_url("abc", "https://example.com")
    assert c.get_url("abc") is None
    c.delete("abc")  # no error
