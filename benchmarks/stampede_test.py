"""Cache stampede test.

For each round: delete one hot key from Redis, then fire N simultaneous redirect requests for
it, and count how many times Postgres looked the link up (index scans on urls.short_code).
Without single-flight, nearly every concurrent request misses and hits the database; with it,
about one request per worker process does.

Run from the project root with the stack up (use WORKERS=4 to see the cross-process effect):
  python benchmarks/stampede_test.py --label single_flight_on
  python benchmarks/stampede_test.py --label single_flight_off
(switch with SINGLE_FLIGHT_ENABLED=true/false when starting the stack)
"""
import argparse
import asyncio
import statistics
import subprocess
import time

import httpx


def sh(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def index_scans() -> int:
    out = sh([
        "docker", "compose", "exec", "-T", "db", "psql", "-U", "shortener", "-t", "-A", "-c",
        "select idx_scan from pg_stat_user_indexes where indexrelname = 'uq_urls_short_code'",
    ])
    return int(out)


def drop_key(code: str) -> None:
    sh(["docker", "compose", "exec", "-T", "redis", "redis-cli", "del", f"url:{code}"])


async def burst(base: str, code: str, n: int) -> list[int]:
    limits = httpx.Limits(max_connections=n, max_keepalive_connections=n)
    async with httpx.AsyncClient(limits=limits, timeout=30) as client:
        responses = await asyncio.gather(
            *[client.get(f"{base}/{code}", follow_redirects=False) for _ in range(n)]
        )
    return [r.status_code for r in responses]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://localhost:8000")
    p.add_argument("--concurrency", type=int, default=200)
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--label", default="run")
    args = p.parse_args()

    r = httpx.post(f"{args.base}/api/v1/urls", json={"long_url": "https://example.com/hot"})
    r.raise_for_status()
    code = r.json()["short_code"]
    print(f"hot link: {code}")

    deltas = []
    for i in range(args.rounds):
        drop_key(code)
        time.sleep(2.5)                      # let earlier stats flush
        before = index_scans()
        statuses = asyncio.run(burst(args.base, code, args.concurrency))
        time.sleep(2.5)                      # Postgres flushes stats about once a second
        after = index_scans()
        delta = after - before
        deltas.append(delta)
        bad = [s for s in statuses if s != 302]
        print(f"round {i + 1}: {args.concurrency} concurrent requests -> {delta} DB lookups"
              + (f"  (non-302 responses: {len(bad)})" if bad else ""))

    print(f"\n[{args.label}] DB lookups per burst of {args.concurrency}: "
          f"min {min(deltas)}, median {statistics.median(deltas)}, max {max(deltas)}")


if __name__ == "__main__":
    main()
