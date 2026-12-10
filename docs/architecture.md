# Architecture

## Components

```mermaid
flowchart LR
    C[Client] --> A["FastAPI app<br/>(N uvicorn workers)"]
    A -->|"1. GET url:code"| R[("Redis<br/>cache + locks")]
    A -->|"2. on miss: SELECT"| P[("PostgreSQL<br/>urls, click_events")]
    A -->|"3. fill cache"| R
    A -.->|"click event"| Q["in-memory queue<br/>(per worker)"]
    Q -->|"batched INSERT"| P
```

- **FastAPI app**: stateless, so it scales by adding workers (or containers) behind a load balancer.
- **Redis**: read-through cache for `code -> long URL`, plus short-lived locks for single-flight loading.
  Treated as an optimisation: if it fails, redirects fall back to PostgreSQL.
- **PostgreSQL**: source of truth. `urls` has a unique index on `short_code`; `click_events` is indexed on
  `(short_code, clicked_at)`. Schema changes go through Alembic.
- **Click recorder**: each worker keeps a bounded in-memory queue and a background thread that writes
  batches. The redirect never waits on it.

## Redirect path

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant R as Redis
    participant P as PostgreSQL
    C->>A: GET /abc123
    A->>R: GET url:abc123
    alt cache hit
        R-->>A: long URL
    else cache miss
        A->>R: SET lock:url:abc123 NX PX 3000
        A->>P: SELECT ... WHERE short_code = 'abc123'
        P-->>A: row (404 / 410 if missing, disabled or expired)
        A->>R: SETEX url:abc123 ttl longURL
        A->>R: release lock
    end
    A->>A: enqueue click event
    A-->>C: 302 Location: long URL
```

If Redis errors or times out, the call is treated as a miss. After 3 consecutive failures a circuit breaker
skips Redis for 5 seconds so a hung Redis does not slow every request.

## Create path

`POST /api/v1/urls` validates the URL, picks a custom alias or generates a random 7-character base62 code, and
inserts. The `UNIQUE` constraint on `short_code` is the source of truth: on a collision the insert fails and is
retried (up to 5 times), which avoids a racy check-then-insert (ADR-001).

## Failure behaviour

| Failure | Behaviour |
|---|---|
| Redis stopped or hung | Redirects keep working from PostgreSQL at no-cache speed; breaker limits timeout cost |
| Analytics queue full | Events are dropped and counted; redirects unaffected |
| Worker crashes | Up to about 1 second of queued click events are lost |
| Link disabled while Redis is down | May keep redirecting until its cache TTL ends (at most 1 hour) |
| Requests for non-existent codes | Always reach PostgreSQL (no negative caching yet) |
