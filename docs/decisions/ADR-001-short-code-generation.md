# ADR-001: Short-code generation

**Status:** Accepted

**Decision:** Random 7-character base62 codes. The UNIQUE constraint on `short_code` is the
source of truth; on `IntegrityError` we retry up to 5 times.

**Why:** 62^7 is about 3.5 trillion codes, so collisions are rare, and handling them teaches
real concurrency behaviour (two requests can pick the same code at the same moment, so a
check-then-insert would be racy; insert-and-catch is not). Random codes are also not
enumerable, unlike a sequence encoded in base62.

**Trade-offs:** Collision probability grows as the table fills (birthday effect). At the
600M-row design target it is still tiny for 7 characters; revisit with 8 characters or a
pre-generated key service if it ever matters. A sequence-based approach would have zero
collisions but exposes creation order.
