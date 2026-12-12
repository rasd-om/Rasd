"""Fixed-window rate limiting. Uses Redis when configured (shared across API replicas), otherwise a
per-process in-memory window, which is only adequate for a single-process deployment."""

from __future__ import annotations

import logging
import threading
import time

from rasd.config import get_settings

log = logging.getLogger("rasd.ratelimit")


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mem: dict[str, tuple[int, int]] = {}
        self._redis = None
        url = get_settings().redis_url
        if url:
            try:
                import redis

                self._redis = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
                self._redis.ping()
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis unavailable for rate limiting, using in-memory limiter: %s", exc)
                self._redis = None

    @property
    def backend(self) -> str:
        return "redis" if self._redis is not None else "memory"

    def hit(self, key: str, limit: int, window: int = 60) -> tuple[bool, int]:
        """Count a hit; return (allowed, seconds until the window resets)."""
        now = int(time.time())
        bucket = now // window
        reset = window - (now % window)
        if self._redis is not None:
            try:
                k = f"rl:{key}:{bucket}"
                pipe = self._redis.pipeline()
                pipe.incr(k)
                pipe.expire(k, window + 1)
                count = int(pipe.execute()[0])
                return count <= limit, reset
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis rate limit failed, falling back to memory: %s", exc)
        with self._lock:
            b, count = self._mem.get(key, (bucket, 0))
            if b != bucket:
                b, count = bucket, 0
            count += 1
            self._mem[key] = (b, count)
            if len(self._mem) > 50_000:
                self._mem = {k: v for k, v in self._mem.items() if v[0] == bucket}
            return count <= limit, reset

    def reset(self) -> None:
        with self._lock:
            self._mem.clear()


_limiter: RateLimiter | None = None


def limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = RateLimiter()
    return _limiter
