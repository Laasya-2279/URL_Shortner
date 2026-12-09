# Benchmark results

Machine: (CPU, RAM, Windows/Docker Desktop version)
Load: 50 users, spawn rate 10/s, 60 s, 95% redirects / 5% creates
Setup: `docker-compose.bench.yml` (no reload), 1 uvicorn worker

| Run | Requests/s | p50 (ms) | p95 (ms) | p99 (ms) | Failures | Notes |
|---|---|---|---|---|---|---|
| No cache, 1 worker  | 210 | 160 | 240 | 310 | 0 | API ~127% CPU (Python-bound), DB 15% |
| Cache, 1 worker     | 388 | 58  | 110 | 170 | 0 | 1.85x throughput; hit ratio 93.5% |
| No cache, 4 workers | 397 | 50  | 150 | 190 | 0 | API ~480% CPU, DB 84%: DB nearly saturated |
| Cache, 4 workers    | 531 | 22  | 61  | 110 | 0 | Locust CPU >90%: load-generator-limited, lower bound |

## Observations

(Fill in after each run: where was the bottleneck? what changed?)
