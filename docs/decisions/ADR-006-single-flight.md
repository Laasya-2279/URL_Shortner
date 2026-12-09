# ADR-006: Single-flight loading to prevent cache stampedes

**Status:** Accepted

**Problem:** When a hot key is missing (expired, evicted, Redis restarted), every concurrent request
misses and queries Postgres for the same row.

**Decision:** On a miss, a request takes a Redis lock (`SET lock:url:{code} token NX PX 3000`).
The lock holder loads from Postgres and fills the cache; other requests poll the cache for up to
0.5 s, and fall back to loading themselves if it never fills or the lock disappears. The lock is
released with a compare-and-delete Lua script so only its owner can release it. If Redis is down,
requests proceed without a lock (fail-open).

**Trade-offs**
- Waiters add up to 0.5 s of latency in the worst case, only for a key that is being reloaded.
- A lock holder that dies leaves the lock for at most 3 s (the PX expiry).
- Works across worker processes because the lock lives in Redis.
- Still not covered: a flood of requests for non-existent codes (needs negative caching).
