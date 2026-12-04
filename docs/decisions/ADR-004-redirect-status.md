# ADR-004: Redirect status code

**Status:** Accepted

**Decision:** Use 302 (temporary redirect).

**Why:** Browsers do not cache 302s, so every click reaches the server and can be counted.
Links can also be disabled or expired and take effect immediately.

**Trade-offs:** More traffic than 301. The Redis cache keeps the cost of that low.
