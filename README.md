# URL Shortener

![CI](https://github.com/Laasya-2279/url-shortener/actions/workflows/ci.yml/badge.svg)

A Bitly-style URL shortener built to practice backend system design: schema and index design, short-code
generation under concurrency, caching, failure handling, async analytics and load testing. Every design
decision is written up as an ADR, and every performance claim has a measurement behind it.

**Stack:** Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy 2.0 + Alembic, Redis 7, Docker Compose, Pytest, Locust.

## Headline results

Measured on one laptop with the load generator on the same machine (50 users, 95% redirects):

| | Requests/s | p50 | p99 |
|---|---|---|---|
| No cache, 1 worker | 300 | 98 ms | 170 ms |
| Redis cache, 1 worker | **508** | **33 ms** | **110 ms** |
| No cache, 4 workers | 532 | 23 ms | 130 ms |
| Redis cache, 4 workers | **704** | **7 ms** | **49 ms** |

One cached worker matches four uncached workers. Details, caveats and the experiments that did not go as
predicted are in [`benchmarks/RESULTS.md`](benchmarks/RESULTS.md).

## Architecture

```mermaid
flowchart LR
    C[Client] --> A["FastAPI app<br/>(N uvicorn workers)"]
    A -->|"1. GET url:code"| R[("Redis<br/>cache + locks")]
    A -->|"2. on miss: SELECT"| P[("PostgreSQL<br/>urls, click_events")]
    A -->|"3. fill cache"| R
    A -.->|"click event"| Q["in-memory queue<br/>(per worker)"]
    Q -->|"batched INSERT"| P
```

See [`docs/architecture.md`](docs/architecture.md) for the redirect sequence, create path and failure behaviour.

## Features

- Create short links with optional custom alias and expiry; soft-delete links
- 302 redirect with Redis read-through cache, invalidated on delete
- Collision-safe code generation (UNIQUE constraint plus retry, no check-then-insert race)
- Circuit breaker and fail-open behaviour when Redis is unavailable
- Single-flight loading so concurrent misses for one key cause one database read
- Asynchronous click analytics (bounded queue, batched writes) and a `/stats` endpoint
- Alembic migrations, 47 automated tests, GitHub Actions CI

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/urls` | Create a short URL (`long_url`, optional `alias`, `expires_at`) |
| GET | `/{code}` | Redirect (302); 404 unknown, 410 expired or disabled |
| GET | `/api/v1/urls/{code}` | Link metadata |
| GET | `/api/v1/urls/{code}/stats` | Total clicks, clicks in the last 24 h, top referrers |
| DELETE | `/api/v1/urls/{code}` | Disable a link |

Interactive docs at `http://localhost:8000/docs`.

## Run

```bash
docker compose up --build
curl -X POST localhost:8000/api/v1/urls -H 'content-type: application/json' \
  -d '{"long_url": "https://example.com/very/long/path", "alias": "demo"}'
curl -i localhost:8000/demo
curl localhost:8000/api/v1/urls/demo/stats
```

## Test

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest -v        # uses in-memory SQLite and fakes; no Docker needed
```

## Benchmark

```powershell
pip install -r requirements-load.txt
.\benchmarks\run_matrix.ps1                  # cache vs no cache, 1 and 4 workers
.\benchmarks\run_matrix.ps1 -Set analytics   # analytics overhead
.\benchmarks\failure_test.ps1                # Redis outage
python benchmarks/stampede_test.py           # cache stampede
```

## Design decisions

| ADR | Decision |
|---|---|
| [001](docs/decisions/ADR-001-short-code-generation.md) | Random base62 codes with a UNIQUE constraint and retry |
| [002](docs/decisions/ADR-002-cache-strategy.md) | Read-through cache, fail-open, circuit breaker |
| [003](docs/decisions/ADR-003-duplicate-urls.md) | A new code for every create request |
| [004](docs/decisions/ADR-004-redirect-status.md) | 302 instead of 301 |
| [005](docs/decisions/ADR-005-async-analytics.md) | Click analytics off the redirect path |
| [006](docs/decisions/ADR-006-single-flight.md) | Single-flight loading against cache stampedes |

## Known limitations

- Benchmarks come from one laptop; the load generator shares the machine. They show relative effects only.
- Click analytics is lossy by design: up to about a second of events is lost if a worker crashes.
- The circuit breaker's benefit under a real Redis hang was not demonstrated end to end (unit-tested only).
- The stampede protection is verified by a unit test; the integration burst showed the problem is small on a
  local database.
- A disabled link can keep redirecting until its cache TTL ends (at most 1 hour) if the invalidation is missed.
- Requests for non-existent codes always hit PostgreSQL (no negative caching).
- No authentication or per-user ownership; no abuse protection beyond input validation.

## What I would change at 100x scale

- **Cache tier:** Redis replicas or a cluster, plus a small in-process LRU for the hottest keys to skip the
  network hop; negative caching for unknown codes.
- **Database:** read replicas for lookups; partition `click_events` by time and drop old partitions.
- **Analytics:** replace the in-process queue with a durable stream (Redis Streams or Kafka) feeding a
  columnar store, so clicks survive crashes and reporting does not load the primary.
- **Code generation:** hand each node a pre-allocated ID range so inserts never collide and retries disappear.
- **Serving:** an async DB driver, more instances behind a load balancer, and edge or CDN caching for the
  hottest links (accepting the analytics and revocation trade-offs of 301 or cached 302).
- **Protection:** rate limiting at the edge (the next project in this portfolio), request tracing and
  Prometheus metrics, and multi-region deployment with regional caches.
