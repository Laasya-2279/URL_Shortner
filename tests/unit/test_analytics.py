from sqlalchemy import select

from app.models.click import ClickEvent
from app.services.analytics import ClickRecorder, hash_ip


def make(session_factory, **kw):
    kw.setdefault("max_queue", 100)
    kw.setdefault("batch_size", 10)
    kw.setdefault("flush_seconds", 1.0)
    return ClickRecorder(session_factory, **kw)


def test_record_and_flush_writes_rows(session_factory):
    rec = make(session_factory)
    for i in range(3):
        assert rec.record("abc", "https://ref.example", "ua", f"10.0.0.{i}")
    assert rec.flush_pending() == 3
    with session_factory() as s:
        rows = s.execute(select(ClickEvent)).scalars().all()
    assert len(rows) == 3
    assert all(r.short_code == "abc" for r in rows)
    assert all(r.ip_hash and len(r.ip_hash) == 64 for r in rows)  # hashed, never the raw IP
    assert rec.written == 3


def test_flush_respects_batch_size(session_factory):
    rec = make(session_factory, batch_size=4)
    for _ in range(10):
        rec.record("abc", None, None, None)
    assert rec.flush_pending() == 4
    assert rec.flush_pending() == 4
    assert rec.flush_pending() == 2
    assert rec.flush_pending() == 0


def test_full_queue_drops_instead_of_blocking(session_factory):
    rec = make(session_factory, max_queue=2)
    assert rec.record("a", None, None, None)
    assert rec.record("a", None, None, None)
    assert rec.record("a", None, None, None) is False
    assert rec.dropped == 1


def test_database_failure_never_raises(session_factory):
    def broken_factory():
        raise RuntimeError("db down")

    rec = ClickRecorder(broken_factory, 100, 10, 1.0)
    rec.record("a", None, None, None)
    assert rec.flush_pending() == 0  # swallowed and counted, not raised
    assert rec.failed == 1


def test_disabled_recorder_records_nothing(session_factory):
    rec = make(session_factory, enabled=False)
    assert rec.record("a", None, None, None) is False
    assert rec.flush_pending() == 0


def test_stop_flushes_remaining_events(session_factory):
    rec = make(session_factory)
    rec.record("a", None, None, None)
    rec.stop()
    with session_factory() as s:
        assert len(s.execute(select(ClickEvent)).scalars().all()) == 1


def test_hash_ip_is_stable_and_salted():
    assert hash_ip("1.2.3.4") == hash_ip("1.2.3.4")
    assert hash_ip("1.2.3.4") != hash_ip("1.2.3.5")
    assert "1.2.3.4" not in hash_ip("1.2.3.4")
    assert hash_ip(None) is None
