"""Lightweight in-memory sliding-window rate limiter for single-worker deployment."""

from collections import deque
import math
import threading
import time

from fastapi import HTTPException, Request

from app.core.config import settings


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_prune = time.monotonic()

    def check(self, key: str) -> int | None:
        """
        Record a request for ``key`` if allowed.

        Returns None when allowed, or retry-after seconds (>= 1) when rate limited.
        """
        if not settings.rate_limit_enabled or self.max_requests <= 0:
            return None

        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            # Periodically prune expired keys so memory remains bounded.
            if now - self._last_prune > max(self.window_seconds, 60):
                stale_keys = [
                    k
                    for k, q in self._buckets.items()
                    if not q or q[-1] <= cutoff
                ]
                for stale_key in stale_keys:
                    del self._buckets[stale_key]
                self._last_prune = now

            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(bucket[0] + self.window_seconds - now))
                return retry_after

            bucket.append(now)
            return None

    def reset(self) -> None:
        """Clear all tracked buckets (intended for automated tests)."""
        with self._lock:
            self._buckets.clear()


login_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.rate_limit_login_max,
    window_seconds=settings.rate_limit_login_window_seconds,
)

register_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.rate_limit_register_max,
    window_seconds=settings.rate_limit_register_window_seconds,
)

chat_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.rate_limit_chat_max,
    window_seconds=settings.rate_limit_chat_window_seconds,
)


def reset_all_rate_limiters() -> None:
    """Reset all rate limiter buckets."""
    login_rate_limiter.reset()
    register_rate_limiter.reset()
    chat_rate_limiter.reset()


def get_client_ip(request: Request) -> str:
    """Resolve the client IP address, respecting reverse-proxy X-Forwarded-For."""
    forwarded_for = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded_for:
        first_hop = forwarded_for.split(",", 1)[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_api_rate_limit(
    limiter: SlidingWindowRateLimiter,
    request: Request,
    *,
    key_prefix: str = "",
) -> None:
    """Raise HTTP 429 for JSON REST routes when rate limit is exceeded."""
    client_key = f"{key_prefix}{get_client_ip(request)}"
    retry_after = limiter.check(client_key)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
