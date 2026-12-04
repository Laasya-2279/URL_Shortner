# ADR-003: Duplicate long URLs

**Status:** Accepted

**Decision:** Every create request produces a new short code, even for a long URL that
already exists.

**Why:** Simpler write path with no lookup on a long, unindexed column, and it lets separate
users or campaigns track the same destination independently.

**Trade-offs:** More rows for repeated URLs. Idempotency can be added later with an
optional client-supplied idempotency key.
