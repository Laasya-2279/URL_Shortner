import threading


class FakeCache:
    """In-memory, thread-safe stand-in for RedisCache (including the single-flight lock API)."""

    def __init__(self):
        self.store = {}
        self.locks = {}
        self._mu = threading.Lock()

    def get_url(self, code):
        with self._mu:
            return self.store.get(code)

    def set_url(self, code, long_url, expires_at=None):
        with self._mu:
            self.store[code] = long_url

    def delete(self, code):
        with self._mu:
            self.store.pop(code, None)

    def acquire_lock(self, code):
        with self._mu:
            if code in self.locks:
                return None
            self.locks[code] = "tok"
            return "tok"

    def release_lock(self, code, token):
        with self._mu:
            self.locks.pop(code, None)

    def is_locked(self, code):
        with self._mu:
            return code in self.locks


class FakeRecorder:
    def __init__(self):
        self.events = []

    def record(self, code, referrer, user_agent, ip):
        self.events.append({"code": code, "referrer": referrer, "user_agent": user_agent, "ip": ip})
        return True
