"""
In-memory sliding-window rate limiter for authentication abuse protection.

NOTE FOR CLOUD MULTI-INSTANCE DEPLOYMENTS:
This in-memory limiter protects a single backend process. Multi-instance cloud
deployments should replace `_SlidingWindowBackend` with a shared Redis store.
"""

import os
import threading
import time
from collections import deque
from typing import Deque, Dict

from fastapi import HTTPException, Request, status

from backend.config import AUTH_RATE_LIMIT_MAX, AUTH_RATE_LIMIT_WINDOW_S, TRUST_PROXY_HEADERS


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter."""

    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _limits(self) -> tuple[int, int]:
        max_req = int(os.environ.get("AUTH_RATE_LIMIT_MAX", str(AUTH_RATE_LIMIT_MAX)))
        win_s = int(os.environ.get("AUTH_RATE_LIMIT_WINDOW_S", str(AUTH_RATE_LIMIT_WINDOW_S)))
        return max_req, win_s

    def check(self, key: str) -> None:
        max_req, win_s = self._limits()
        now = time.monotonic()
        cutoff = now - win_s

        with self._lock:
            q = self._buckets.setdefault(key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_req:
                retry_after = max(1, int(win_s - (now - q[0]))) if q else win_s
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many authentication attempts. Please wait and try again.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


auth_rate_limiter = InMemoryRateLimiter()


def client_rate_key(request: Request, action: str) -> str:
    """Derive a rate-limit bucket key from client IP (ignoring spoofable headers unless trusted)."""
    host = request.client.host if request.client else "unknown"
    if TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if forwarded:
            host = forwarded
    return f"{action}:{host}"
