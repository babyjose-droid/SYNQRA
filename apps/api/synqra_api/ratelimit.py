"""Per-user request rate limits. Redis (shared across tasks) when configured; else per-process memory."""

import time
from collections import defaultdict, deque

from .config import get_settings
from .errors import APIError

_windows: dict[str, deque[float]] = defaultdict(deque)
_redis = None


async def check_rate_limit(key: str, limit: int | None = None) -> None:
    s = get_settings()
    limit = limit or s.rate_limit_per_minute
    if s.redis_url:
        global _redis
        if _redis is None:
            from redis.asyncio import Redis

            _redis = Redis.from_url(s.redis_url)
        bucket = f"rl:{key}:{int(time.time() // 60)}"
        count = await _redis.incr(bucket)
        if count == 1:
            await _redis.expire(bucket, 70)
        if count > limit:
            raise APIError(429, "rate_limited", "Too many requests. Please slow down.")
        return
    now = time.monotonic()
    window = _windows[key]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= limit:
        raise APIError(429, "rate_limited", "Too many requests. Please slow down.")
    window.append(now)


def reset_memory_limits() -> None:
    _windows.clear()
