# ADR-005: Click analytics off the redirect path

**Status:** Accepted

**Decision:** The redirect handler only puts a small event on a bounded in-memory queue
(`ClickRecorder.record`). A background thread per worker process drains the queue and writes batches
(up to 500 events or every second) with one multi-row INSERT into `click_events`.

**Why:** Writing a row per click would add a database write to the hottest path and make redirects
depend on Postgres write latency. Queueing is microseconds and cannot fail the redirect.

**Trade-offs**
- Events are lost if a worker crashes before a flush (at most about one second of clicks per worker).
- If the queue is full (database too slow) events are dropped and counted rather than blocking.
- Stats lag by about a second.
- IPs are stored only as a salted SHA-256 hash. Set `IP_HASH_SALT` in real deployments.
- A durable alternative is a Redis stream or the message broker from project 2, at the cost of
  an extra network hop per click. Not needed at this scale.
