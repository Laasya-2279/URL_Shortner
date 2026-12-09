from app.models.click import ClickEvent


def create(client, **body):
    body.setdefault("long_url", "https://example.com/a")
    return client.post("/api/v1/urls", json=body)


def test_redirect_records_click_event(client, fake_recorder):
    code = create(client).json()["short_code"]
    r = client.get(f"/{code}", headers={"referer": "https://news.example", "user-agent": "pytest"})
    assert r.status_code == 302
    assert len(fake_recorder.events) == 1
    ev = fake_recorder.events[0]
    assert ev["code"] == code
    assert ev["referrer"] == "https://news.example"
    assert ev["user_agent"] == "pytest"


def test_cache_hit_also_records(client, fake_recorder):
    code = create(client).json()["short_code"]
    client.get(f"/{code}")  # miss
    client.get(f"/{code}")  # hit
    assert len(fake_recorder.events) == 2


def test_failed_redirects_record_nothing(client, fake_recorder):
    assert client.get("/missing1").status_code == 404
    code = create(client).json()["short_code"]
    client.delete(f"/api/v1/urls/{code}")
    assert client.get(f"/{code}").status_code == 410
    assert fake_recorder.events == []


def test_stats_endpoint(client, db_session):
    code = create(client).json()["short_code"]
    for ref in ["https://a.example", "https://a.example", "https://b.example", None]:
        db_session.add(ClickEvent(short_code=code, referrer=ref))
    db_session.commit()
    stats = client.get(f"/api/v1/urls/{code}/stats").json()
    assert stats["total_clicks"] == 4
    assert stats["clicks_last_24h"] == 4
    assert stats["top_referrers"][0] == {"referrer": "https://a.example", "clicks": 2}


def test_stats_unknown_code_404(client):
    assert client.get("/api/v1/urls/nope123/stats").status_code == 404
