# ADR-002: Cache strategy

**Status:** Accepted

**Decision:** Read-through cache in Redis keyed `url:{code}` holding the long URL.
- Only active, non-expired links are cached.
- TTL = min(default 3600 s, seconds until the link expires).
- Delete/disable removes the key after the DB update.
- Any Redis error is logged and treated as a miss (fail-open), so Redis is an optimisation,
  never a dependency for correctness.

**Why:** Redirects are read-heavy (about 100:1). A hit avoids the ORM query, the connection-pool
checkout and the Postgres round trip.

**Known trade-offs and races**
- Invalidation window: between the DB update and the cache delete, or if the delete fails
  while Redis is down, a disabled link can keep redirecting until its TTL ends (at most 1 hour).
  Acceptable here; shorten the TTL or add versioned keys if stricter behaviour is required.
- Cache stampede: when a hot key is missing, many concurrent requests hit the DB at once.
  Addressed in the next step (single-flight lock) and measured separately.
- With Redis down, every request pays the Redis timeout (200 ms) before falling back.
  A circuit breaker would avoid this; noted as future work.
