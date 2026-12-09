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
"""Load test: read-heavy mix (95% redirects, 5% creates).

- FastHttpUser: cheaper per request than HttpUser, so the load generator is less likely to
  be the bottleneck.
- Links are seeded ONCE at test start (plain `requests`, not counted in stats) and every
  user reads from that shared pool.
- Redirects are NEVER followed. Each redirect request must return 302, otherwise it is
  reported as a failure (so a followed redirect to example.com cannot silently skew results).

Run via benchmarks/run_matrix.ps1, or by hand:
  locust -f tests/load/locustfile.py --host http://localhost:8000 --headless \
    -u 50 -r 50 -t 60s --reset-stats --only-summary --csv benchmarks/results/manual
"""
import random
import json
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

    def on_start(self):
        # Locust 2.32.x reads `client.redirect_resonse_codes` (sic) inside
        # FastHttpSession.request() and crashes if the installed geventhttpclient only has
        # the correctly spelled `redirect_response_codes`. Set both, to an empty tuple, so the
        # attribute exists and redirects are never followed.
        ua = self.client.client
        ua.redirect_resonse_codes = ()
        ua.redirect_response_codes = ()

    @task(95)
    def redirect(self):
        with self.client.get(
            f"/{random.choice(CODES)}", name="GET /[code]", catch_response=True
        ) as r:
            if r.status_code == 302:
                r.success()
            else:
                r.failure(f"expected 302, got {r.status_code}")

    @task(5)
    def create(self):
        r = self.client.post(
            "/api/v1/urls",
            json={"long_url": f"https://example.com/page/{random.randint(1, 10**9)}"},
            name="POST /api/v1/urls",
        )
        if r.status_code == 201:
            CODES.append(json.loads(r.text)["short_code"])