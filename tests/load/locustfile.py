"""Load test: read-heavy mix (95% redirects, 5% creates).

Differences from the first version (so results are cleaner):
- FastHttpUser: much cheaper per request than HttpUser, so the load generator is less likely
  to be the bottleneck.
- Links are seeded ONCE at test start (not counted in stats, done with plain `requests`),
  and every user reads from that shared pool. No seeding traffic overlaps the measurement.

Run via benchmarks/run_matrix.ps1, or by hand:
  locust -f tests/load/locustfile.py --host http://localhost:8000 --headless \
    -u 50 -r 50 -t 60s --reset-stats --only-summary --csv benchmarks/results/manual
"""
import random
from concurrent.futures import ThreadPoolExecutor

import requests
from locust import FastHttpUser, between, events, task

SEED_LINKS = 300
CODES: list[str] = []


def _create(host: str, i: int):
    r = requests.post(
        f"{host}/api/v1/urls",
        json={"long_url": f"https://example.com/seed/{i}/{random.randint(1, 10**9)}"},
        timeout=10,
    )
    return r.json()["short_code"] if r.status_code == 201 else None


@events.test_start.add_listener
def seed_links(environment, **kwargs):
    CODES.clear()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for code in pool.map(lambda i: _create(environment.host, i), range(SEED_LINKS)):
            if code:
                CODES.append(code)
    print(f"Seeded {len(CODES)} links")


class ShortenerUser(FastHttpUser):
    wait_time = between(0.01, 0.1)

    @task(95)
    def redirect(self):
        self.client.get(f"/{random.choice(CODES)}", allow_redirects=False, name="GET /[code]")

    @task(5)
    def create(self):
        r = self.client.post(
            "/api/v1/urls",
            json={"long_url": f"https://example.com/page/{random.randint(1, 10**9)}"},
            name="POST /api/v1/urls",
        )
        if r.status_code == 201:
            CODES.append(r.json()["short_code"])
