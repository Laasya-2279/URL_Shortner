"""Load test: read-heavy mix (about 95 percent redirects, 5 percent creates).

Run (headless, 60s, 50 users):
  locust -f tests/load/locustfile.py --host http://localhost:8000 \
    --headless -u 50 -r 10 -t 60s --csv benchmarks/baseline
"""
import random

from locust import HttpUser, between, task

SEED_LINKS = 200


class ShortenerUser(HttpUser):
    wait_time = between(0.01, 0.1)

    def on_start(self):
        # Each simulated user seeds its own links so redirects always hit real rows.
        self.codes = []
        for i in range(SEED_LINKS // 10):
            r = self.client.post(
                "/api/v1/urls",
                json={"long_url": f"https://example.com/seed/{random.randint(1, 10**9)}"},
                name="POST /api/v1/urls (seed)",
            )
            if r.status_code == 201:
                self.codes.append(r.json()["short_code"])

    @task(95)
    def redirect(self):
        if not self.codes:
            return
        code = random.choice(self.codes)
        self.client.get(f"/{code}", allow_redirects=False, name="GET /[code]")

    @task(5)
    def create(self):
        r = self.client.post(
            "/api/v1/urls",
            json={"long_url": f"https://example.com/page/{random.randint(1, 10**9)}"},
            name="POST /api/v1/urls",
        )
        if r.status_code == 201:
            self.codes.append(r.json()["short_code"])
