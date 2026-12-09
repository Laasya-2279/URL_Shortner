"""Click analytics, kept off the redirect path.

The redirect handler only does `recorder.record(...)`: build a small dict and put it on a
bounded in-memory queue (microseconds, never touches the database). A background thread
drains the queue and writes batches with one multi-row INSERT.

Trade-offs (ADR-005): events are lost if the process crashes before a flush, and are dropped
(and counted) if the queue is full. Redirects never wait for, or fail because of, analytics.
"""
import hashlib
import logging
import queue
import threading
from functools import lru_cache

from sqlalchemy import insert

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.click import ClickEvent
from app.models.url import utcnow

log = logging.getLogger("analytics")


def _trunc(value: str | None, n: int = 512) -> str | None:
    return value[:n] if value else None


def hash_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    return hashlib.sha256(f"{settings.ip_hash_salt}:{ip}".encode()).hexdigest()


class ClickRecorder:
    def __init__(self, session_factory, max_queue: int, batch_size: int,
                 flush_seconds: float, enabled: bool = True):
        self._session_factory = session_factory
        self._queue: queue.Queue = queue.Queue(maxsize=max_queue)
        self.batch_size = batch_size
        self.flush_seconds = flush_seconds
        self.enabled = enabled
        self.dropped = 0
        self.written = 0
        self.failed = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def record(self, code: str, referrer: str | None, user_agent: str | None, ip: str | None) -> bool:
        if not self.enabled:
            return False
        event = {
            "short_code": code,
            "clicked_at": utcnow(),
            "referrer": _trunc(referrer),
            "user_agent": _trunc(user_agent),
            "ip_hash": hash_ip(ip),
        }
        try:
            self._queue.put_nowait(event)
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def flush_pending(self) -> int:
        """Write up to one batch. Returns how many events were written."""
        rows = []
        while len(rows) < self.batch_size:
            try:
                rows.append(self._queue.get_nowait())
            except queue.Empty:
                break
        if not rows:
            return 0
        try:
            with self._session_factory() as session:
                session.execute(insert(ClickEvent), rows)
                session.commit()
        except Exception:
            log.exception("analytics flush failed; dropping %d events", len(rows))
            self.failed += len(rows)
            return 0
        self.written += len(rows)
        return len(rows)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(self.flush_seconds)
            while self.flush_pending() == self.batch_size:
                pass

    def start(self) -> None:
        if self.enabled and self._thread is None:
            self._thread = threading.Thread(target=self._run, name="click-recorder", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        while self._queue.qsize() and self.flush_pending():
            pass
        if self.dropped or self.failed:
            log.warning("analytics: written=%d dropped=%d failed=%d", self.written, self.dropped, self.failed)


@lru_cache
def get_recorder() -> ClickRecorder:
    return ClickRecorder(
        SessionLocal,
        settings.analytics_queue_size,
        settings.analytics_batch_size,
        settings.analytics_flush_seconds,
        enabled=settings.analytics_enabled,
    )
