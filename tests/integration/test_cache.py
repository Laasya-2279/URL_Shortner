from datetime import datetime, timedelta, timezone

from app.models.url import Url


def create(client, **body):
    body.setdefault("long_url", "https://example.com/cached")
    return client.post("/api/v1/urls", json=body)


def test_miss_fills_cache_then_hit_skips_db(client, db_session, fake_cache):
    code = create(client).json()["short_code"]
    assert code not in fake_cache.store

    assert client.get(f"/{code}").status_code == 302
    assert fake_cache.store[code] == "https://example.com/cached"

    # Remove the row: a cache hit must still redirect, proving the DB was not consulted.
    db_session.query(Url).filter_by(short_code=code).delete()
    db_session.commit()
    r = client.get(f"/{code}")
    assert r.status_code == 302
    assert r.headers["location"] == "https://example.com/cached"


def test_delete_invalidates_cache(client, fake_cache):
    code = create(client).json()["short_code"]
    client.get(f"/{code}")
    assert code in fake_cache.store

    assert client.delete(f"/api/v1/urls/{code}").status_code == 204
    assert code not in fake_cache.store
    assert client.get(f"/{code}").status_code == 410


def test_expired_link_is_not_cached(client, db_session, fake_cache):
    code = create(
        client, expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    ).json()["short_code"]
    url = db_session.query(Url).filter_by(short_code=code).one()
    url.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    assert client.get(f"/{code}").status_code == 410
    assert code not in fake_cache.store


def test_unknown_code_is_not_cached(client, fake_cache):
    assert client.get("/missing1").status_code == 404
    assert "missing1" not in fake_cache.store
