"""Shared rate limiting backed by Redis, with a local fallback.

The old limiter kept counters in a Python dictionary. That breaks as soon as
you run two workers: each worker has its own memory, so a caller gets two
budgets. Redis makes the budget shared across every process and machine.

If Redis is unavailable in development, the limiter falls back to memory and
logs a warning, so the demo still works. In production, fix Redis rather than
relying on per-process limits.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import Request

from server.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    allowed: bool
    retry_after: int
    remaining: int


class MemoryRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_cleanup = time.monotonic()

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now = time.monotonic()
        window = max(1, window_seconds)
        limit = max(1, limit)
        with self._lock:
            self._maybe_cleanup(now, window)
            bucket = self._hits.setdefault(key, deque())
            cutoff = now - window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window - now) + 1)
                return RateLimitResult(False, retry_after, 0)
            bucket.append(now)
            return RateLimitResult(True, 0, max(0, limit - len(bucket)))

    def _maybe_cleanup(self, now: float, window: int) -> None:
        if now - self._last_cleanup < 300:
            return
        self._last_cleanup = now
        cutoff = now - window
        stale = [
            key for key, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff
        ]
        for key in stale:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._last_cleanup = time.monotonic()


# Atomic sliding window: remove old hits, count, and add the current hit.
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry_ms = 0
  if oldest[2] then
    retry_ms = tonumber(oldest[2]) + window - now
  end
  return {0, math.max(1, math.ceil(retry_ms / 1000))}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, 0}
"""


class RedisRateLimiter:
    def __init__(self, url: str) -> None:
        import redis

        self.client = redis.Redis.from_url(
            url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
        )

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now_ms = int(time.time() * 1000)
        window_ms = max(1, window_seconds) * 1000
        member = f"{now_ms}:{time.perf_counter_ns()}"
        allowed, retry_after = self.client.eval(
            _SLIDING_WINDOW_LUA,
            1,
            f"nd:rl:{key}",
            now_ms,
            window_ms,
            max(1, limit),
            member,
        )
        return RateLimitResult(bool(int(allowed)), int(retry_after), 0)


class RateLimiter:
    """Try Redis first; fall back to memory only if Redis is down."""

    def __init__(self) -> None:
        self._memory = MemoryRateLimiter()
        self._redis: RedisRateLimiter | None = None
        self._redis_failed = False
        self._lock = threading.Lock()

    def _get_redis(self) -> RedisRateLimiter:
        with self._lock:
            if self._redis is None:
                self._redis = RedisRateLimiter(get_settings().redis_url)
            return self._redis

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        try:
            return self._get_redis().check(key, limit, window_seconds)
        except Exception as exc:
            if not self._redis_failed:
                logger.warning(
                    "Redis rate limiter unavailable (%s); using per-process fallback. "
                    "Start Redis and run multiple workers safely.",
                    exc,
                )
                self._redis_failed = True
            return self._memory.check(key, limit, window_seconds)

    def reset(self) -> None:
        self._memory.reset()


def redis_healthy() -> bool:
    try:
        limiter = _limiter._get_redis()  # noqa: SLF001 - small internal check
        return bool(limiter.client.ping())
    except Exception:
        return False


def client_identifier(request: Request) -> str:
    settings = get_settings()
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first[:80]
    client = request.client
    if client is not None and client.host:
        return client.host[:80]
    return "unknown"


_limiter = RateLimiter()


def get_rate_limiter() -> RateLimiter:
    return _limiter
