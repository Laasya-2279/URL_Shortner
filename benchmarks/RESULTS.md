# Benchmark results

Machine: (CPU, RAM, Windows/Docker Desktop version)
Load: 50 users, spawn rate 10/s, 60 s, 95% redirects / 5% creates
Setup: `docker-compose.bench.yml` (no reload), 1 uvicorn worker

| Run | Requests/s | p50 (ms) | p95 (ms) | p99 (ms) | Failures | Notes |
|---|---|---|---|---|---|---|
| Baseline (no cache) | | | | | | |
| Redis cache | | | | | | |
| Cache + stampede protection | | | | | | |

## Observations

(Fill in after each run: where was the bottleneck? what changed?)
