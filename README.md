# URL Shortener

Bitly-style service built to practice backend system design: schema and index design,
short-code generation, caching, async analytics, load testing and failure handling.

**Stack:** Python 3.12, FastAPI, PostgreSQL, SQLAlchemy 2.0, Redis (week 2), Docker, Pytest, Locust.

## Run

```bash
docker compose up --build
# API docs: http://localhost:8000/docs
```

## Test (uses in-memory SQLite, no Docker needed)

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
```

## Status

- [x] Milestone 1: requirements, capacity estimate, schema, API design (see project doc)
- [x] Core: create, redirect, custom alias, expiry, soft delete, collision retry
- [ ] Alembic migrations
- [ ] Redis read-through cache + stampede protection
- [ ] Async click analytics
- [ ] Locust benchmarks (before/after cache)
- [ ] Failure tests (Redis down, slow DB)

## Design decisions

See `docs/decisions/`.
