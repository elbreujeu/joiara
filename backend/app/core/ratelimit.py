from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """Small in-memory sliding-window limiter for local/dev.

    Replace with Redis/DB-backed limiter when running multiple API instances.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


def enforce_rate_limit(
    request, *, key: str, limit: int, window_seconds: int
) -> None:
    """Raise a 429 AppError when the per-user/IP limit is exceeded."""
    from app.core.errors import AppError

    limiter: RateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        return
    allowed, retry_after = limiter.hit(key, limit, window_seconds)
    if not allowed:
        raise AppError(
            429,
            "rate_limited",
            "Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
