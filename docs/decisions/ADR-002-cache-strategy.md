# ADR-002: Cache strategy and failure behaviour

**Status:** Accepted

**Decision:** Read-through cache in Redis keyed `url:{code}` holding the long URL.
- Only active, non-expired links are cached; TTL = min(default 3600 s, seconds until expiry).
- Delete/disable removes the key after the DB update.
- Redis is an optimisation, never a dependency: errors are logged and treated as a miss (fail-open).
- A circuit breaker opens after 3 consecutive Redis failures and skips Redis for 5 s, then lets
  one probe through. This stops a hung Redis from adding its 200 ms timeout to every request.

**Why:** Redirects are read-heavy (about 100:1). A hit avoids the ORM query, the pool checkout and
the Postgres round trip.

**Trade-offs**
- Invalidation window: between the DB update and the cache delete, or if the delete is skipped
  because Redis is down or the breaker is open, a disabled link can keep redirecting until its TTL
  ends (at most 1 hour). Acceptable here; use a shorter TTL or versioned keys for stricter behaviour.
- While the breaker is open every request goes to Postgres, so throughput falls back to the no-cache
  level. That is the intended degraded mode.
- Failed lookups (404/410) are not cached, so repeated requests for non-existent codes still hit the DB.
  Negative caching would fix this; noted as future work.
