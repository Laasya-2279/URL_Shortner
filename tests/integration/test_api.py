from datetime import datetime, timedelta, timezone


def create(client, **body):
    body.setdefault("long_url", "https://example.com/some/long/path")
    return client.post("/api/v1/urls", json=body)


def test_create_and_redirect(client):
    r = create(client)
    assert r.status_code == 201
    code = r.json()["short_code"]
    assert len(code) == 7
    redirect = client.get(f"/{code}")
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "https://example.com/some/long/path"


def test_custom_alias_and_conflict(client):
    assert create(client, alias="my-link").status_code == 201
    assert create(client, alias="my-link").status_code == 409


def test_invalid_url_rejected(client):
    assert create(client, long_url="not-a-url").status_code == 422
    assert create(client, long_url="javascript:alert(1)").status_code == 422


def test_reserved_alias_rejected(client):
    assert create(client, alias="docs").status_code == 400


def test_unknown_code_404(client):
    assert client.get("/nope123").status_code == 404


def test_expired_link_410(client, db_session):
    from app.models.url import Url

    r = create(client, expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
    code = r.json()["short_code"]
    url = db_session.query(Url).filter_by(short_code=code).one()
    url.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert client.get(f"/{code}").status_code == 410


def test_past_expiry_rejected(client):
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert create(client, expires_at=past).status_code == 400


def test_delete_disables_link(client):
    code = create(client).json()["short_code"]
    assert client.delete(f"/api/v1/urls/{code}").status_code == 204
    assert client.get(f"/{code}").status_code == 410
    assert client.get(f"/api/v1/urls/{code}").json()["is_active"] is False
