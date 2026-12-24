"""A small in-memory sliding-window rate limiter.

Good enough for one server process. With several workers each keeps its own
counts, so put a shared store such as Redis behind `RateLimiter` before scaling out.
"""
import os
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

# Drop idle keys at most this often (seconds)
SWEEP_INTERVAL = 60.0
# Hard cap on tracked keys so a flood of distinct keys cannot exhaust memory
MAX_KEYS = 50_000


class RateLimiter:
    def __init__(self, max_keys: int = MAX_KEYS, sweep_interval: float = SWEEP_INTERVAL, clock=time.monotonic):
        self._clock = clock
        self._hits: dict[str, deque] = {}
        # Longest window each key was used with, so the sweep knows when it is idle
        self._windows: dict[str, float] = {}
        self._lock = threading.Lock()
        self.max_keys = max_keys
        self.sweep_interval = sweep_interval
        self._last_sweep = clock()

    def _prune(self, key: str, now: float) -> deque | None:
        hits = self._hits.get(key)
        if hits is None:
            return None
        window = self._windows.get(key, 0.0)
        while hits and hits[0] <= now - window:
            hits.popleft()
        if not hits:
            del self._hits[key]
            self._windows.pop(key, None)
            return None
        return hits

    def _sweep(self, now: float):
        for key in list(self._hits):
            self._prune(key, now)
        self._last_sweep = now

    def hit(self, key: str, limit: int, window_seconds: float) -> bool:
        """Records a request and says whether it is within the limit."""
        now = self._clock()
        with self._lock:
            if now - self._last_sweep >= self.sweep_interval:
                self._sweep(now)
            hits = self._hits.get(key)
            if hits is not None:
                while hits and hits[0] <= now - window_seconds:
                    hits.popleft()
                if len(hits) >= max(limit, 0) and hits:
                    return False
            if limit <= 0:
                if hits is not None and not hits:
                    del self._hits[key]
                    self._windows.pop(key, None)
                return False
            if hits is None:
                if len(self._hits) >= self.max_keys:
                    self._sweep(now)
                    if len(self._hits) >= self.max_keys:
                        # Still full of live keys: evict the oldest-inserted one
                        oldest = next(iter(self._hits))
                        del self._hits[oldest]
                        self._windows.pop(oldest, None)
                hits = self._hits[key] = deque()
            self._windows[key] = max(self._windows.get(key, 0.0), window_seconds)
            hits.append(now)
            return True

    def key_count(self) -> int:
        with self._lock:
            return len(self._hits)

    def reset(self):
        with self._lock:
            self._hits.clear()
            self._windows.clear()
            self._last_sweep = self._clock()


limiter = RateLimiter()


def enforce(key: str, limit: int, window_seconds: float = 60):
    """Raises 429 once `key` has made `limit` requests inside the window."""
    if not limiter.hit(key, limit, window_seconds):
        raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")


def trusted_proxy_count() -> int:
    try:
        return max(0, int(os.getenv("TRUSTED_PROXY_COUNT", "0") or 0))
    except ValueError:
        return 0


def client_ip(request: Request) -> str:
    """The caller's IP address.

    X-Forwarded-For is set by whoever sent the request, so it is only trusted when
    TRUSTED_PROXY_COUNT says how many proxies we sit behind. Each trusted proxy appends
    the address it saw, so the client is that many entries from the right; anything
    further left could have been written by the client itself.
    """
    direct = request.client.host if request.client else "unknown"
    proxies = trusted_proxy_count()
    if proxies <= 0:
        return direct
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return direct
    entries = [part.strip() for part in forwarded.split(",") if part.strip()]
    if len(entries) < proxies:
        # Fewer hops than configured: the left-most is the best we have, and it was
        # still written by our own first proxy
        return entries[0] if entries else direct
    return entries[-proxies]
