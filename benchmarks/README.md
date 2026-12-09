# URL Shortener

Bitly-style service built to practice backend system design: schema and index design,
short-code generation, caching, failure handling, async analytics and load testing.

**Stack:** Python 3.12, FastAPI, PostgreSQL, SQLAlchemy 2.0 + Alembic, Redis, Docker, Pytest, Locust.

## Run

```bash
docker compose up --build
# API docs: http://localhost:8000/docs
```

## Test (in-memory SQLite and fakes, no Docker needed)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -v
```

## Try it

```bash
curl -X POST localhost:8000/api/v1/urls -H 'content-type: application/json' \
  -d '{"long_url": "https://example.com/very/long/path", "alias": "demo"}'
curl -i localhost:8000/demo
curl localhost:8000/api/v1/urls/demo/stats
```

## Status

- [x] Core: create, redirect, custom alias, expiry, soft delete, collision retry
- [x] Alembic migrations
- [x] Redis read-through cache, fail-open, invalidation on delete
- [x] Circuit breaker around Redis
- [x] Single-flight loading (cache stampede protection)
- [x] Async click analytics + stats endpoint
- [x] Benchmarks: no-cache vs cache, 1 vs 4 workers (`benchmarks/RESULTS.md`)
- [ ] Failure test results (`benchmarks/failure_test.ps1`)
- [ ] Stampede test results (`benchmarks/stampede_test.py`)
- [ ] Analytics overhead results (`benchmarks/run_matrix.ps1 -Set analytics`)

## Design decisions

See `docs/decisions/` (ADR-001 to ADR-006).
