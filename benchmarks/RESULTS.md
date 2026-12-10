# Benchmark results

All numbers come from a single laptop that runs the API, PostgreSQL, Redis, Docker Desktop (WSL2) and the
load generator together, so they show **relative** effects of each design choice, not production capacity.

## Environment

- CPU: <!-- FILL: model from Task Manager --> (10 cores / 12 threads), Windows, Docker Desktop with 7.6 GiB
- Power: plugged in, Windows power mode "Best performance" (see "Lessons" below for why this matters)
- Stack: uvicorn (1 or 4 workers), PostgreSQL 16, Redis 7, Python 3.12 in Docker
- Load: Locust 2.32.5 `FastHttpUser`, 50 users, 60 s, 95% redirects / 5% creates, 300 pre-seeded links
  read from a shared pool. Redirects are never followed; each must return 302 or it counts as a failure.
- Reproduce: `.\benchmarks\run_matrix.ps1` (core), `-Set analytics`, `.\benchmarks\failure_test.ps1`,
  `python benchmarks/stampede_test.py`

## 1. Cache effect (`GET /{code}`, 0 failures in every run)

| Run | Requests/s | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|
| No cache, 1 worker | 300 | 98 | 140 | 170 |
| **Cache, 1 worker** | **508** | **33** | **69** | **110** |
| No cache, 4 workers | 532 | 23 | 87 | 130 |
| **Cache, 4 workers** | **704** | **7** | **36** | **49** |

- At 1 worker the cache gives **1.7x throughput**, p50 down 66%, p99 down 35%.
- At 4 workers it gives **1.3x throughput**, p50 down 70%, p99 down 62%.
- **One cached worker (508 req/s) roughly matches four uncached workers (532 req/s).**
- With one worker the API process is the bottleneck (Python CPU about 130%, database mostly idle).
  Without the cache and with 4 workers, PostgreSQL CPU reached about 84%; with the cache it was about 12%
  (from `docker stats` samples taken during an earlier session).
- Cache hit ratio was about 93.5% in an earlier session. Almost all misses were first reads of the 300
  seeded links and of links created during the run, so real traffic with hot links would score higher.
- At 4 workers with the cache, Locust did not report CPU saturation in the final session, but the load
  generator shares the machine, so the true server limit is likely higher than 704 req/s.

## 2. Click analytics overhead (cache on)

| Run | Requests/s | p50 | p95 | p99 | Click rows written |
|---|---|---|---|---|---|
| Analytics off, 1 worker | 240 | 130 | 250 | 340 | n/a |
| Analytics on, 1 worker | 267 | 110 | 210 | 320 | 15,082 |
| Analytics off, 4 workers | 471 | 37 | 93 | 140 | n/a |
| Analytics on, 4 workers | 474 | 38 | 91 | 140 | 27,170 |

- No measurable cost: differences are within run-to-run noise (the 1-worker "on" run being faster is noise).
- No events lost: Locust served 15,081 and 27,167 redirects, and the table holds 15,082 and 27,170 rows.
- These runs are from an earlier, slower session than section 1, so compare the on/off rows only with each
  other, not with the table above.

## 3. Redis outage

Redis was disrupted for about 30 seconds in the middle of a 90 s run (1 worker, cache on). `GET` rows,
10 second windows, **0 failures in every window of every run**.

| Scenario | Before | During outage | After |
|---|---|---|---|
| Redis hung (`CLIENT PAUSE`), breaker off | 475 req/s, p50 35 ms | 280-340 req/s, p50 89-108 ms | 474-496 req/s, p50 35 ms |
| Redis hung, breaker on | 504 req/s, p50 29 ms | 279-366 req/s, p50 85-112 ms | 245-390 req/s, p50 62-108 ms |
| Redis stopped (earlier session) | ~250 req/s, p50 ~125 ms | ~165-190 req/s, p50 ~210 ms | ~296 req/s, p50 ~107 ms |

- **Fail-open works:** no request failed in any scenario, and throughput during the outage was about the
  no-cache level (about 280 req/s, compare 300 req/s in section 1).
- **The breaker's benefit was not demonstrated end to end.** I expected the no-breaker run to collapse
  (every Redis call waiting out a 200 ms timeout), and it did not: both runs look alike. I do not yet know why.
  The breaker's state machine (opens after 3 failures, skips calls, probes after the cooldown, closes on
  success) is covered by unit tests; its value under a real hang is unproven here.
- In the breaker run, throughput after recovery stayed below its pre-outage level for the rest of the run.
  I did not investigate; it may be noise.
- One early run showed a few requests taking up to 7.4 s when Redis was stopped. Unverified guess: a blocking
  DNS lookup of the vanished `redis` hostname, which the Redis timeouts do not cover.

## 4. Cache stampede (200 simultaneous requests for one uncached key, 4 workers, 5 rounds)

| | PostgreSQL lookups per burst |
|---|---|
| Single-flight off | 5, 4, 2, 4, 3 (median 4) |
| Single-flight on | 1, 0, 2, 1, 5 (median 1) |

- Even with protection off, only about 4 of 200 requests reached the database. The first request fills the
  cache within milliseconds and requests do not arrive at exactly the same instant, so on a local database
  the stampede mostly limits itself.
- The median fell from 4 to 1, but five rounds and a lagging statistics counter are not enough to call it proven.
- The mechanism itself is verified by a unit test: 30 concurrent misses cause 1 database load with single-flight
  and 10 of 10 without it. The protection would matter for slow queries and very hot keys, which this setup
  does not reproduce.

## Lessons

- **Absolute numbers depend on the machine's power state.** My first session (on battery, throttled CPU) gave
  210 / 388 / 397 / 531 req/s for the four core runs; the plugged-in session gave 300 / 508 / 532 / 704, 30-40%
  faster across the board, including runs whose code path had not changed. Only compare runs from the same
  session. The cache speedup ratio stayed similar (1.85x vs 1.7x at 1 worker).
- **The load generator can be the bottleneck.** The default Locust `HttpUser` used about a full core and was
  limiting results; switching to `FastHttpUser` fixed that.
- **A test that does not show the effect is still a result.** The stampede and breaker experiments did not
  reproduce the dramatic failures I predicted; they are reported as measured.
