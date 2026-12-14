from __future__ import annotations

import json
import logging
import time
from collections import defaultdict, deque
from typing import Any

from app.core.config import Settings, get_settings

logger = logging.getLogger("xmetai.redis")


class CacheAndRateLimitService:
    """Async Redis wrapper with safe in-memory fallback when Redis is unavailable."""

    NAMESPACE = "xmetai:food:v2"

    def __init__(self, redis_url: str | None = None) -> None:
        self.redis_url = redis_url
        self._redis: Any = None
        self._mem_cache: dict[str, tuple[float, str]] = {}
        self._mem_windows: dict[str, deque[float]] = defaultdict(deque)

    async def connect(self) -> None:
        if not self.redis_url:
            return
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(
                self.redis_url,
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=3,
            )
            await client.ping()
            self._redis = client
            logger.info("Connected to Redis")
        except Exception as exc:
            logger.warning("Redis unavailable, using in-memory fallback: %s", exc)
            self._redis = None

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None

    async def ping(self) -> bool:
        if self._redis is None:
            return False
        try:
            return bool(await self._redis.ping())
        except Exception:
            return False

    def _key(self, suffix: str) -> str:
        return f"{self.NAMESPACE}:{suffix}"

    async def get_json(self, suffix: str) -> Any | None:
        key = self._key(suffix)
        if self._redis is not None:
            try:
                raw = await self._redis.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                return None
        entry = self._mem_cache.get(key)
        if not entry:
            return None
        expires_at, raw = entry
        if expires_at < time.monotonic():
            self._mem_cache.pop(key, None)
            return None
        return json.loads(raw)

    async def set_json(self, suffix: str, value: Any, ttl_seconds: int = 300) -> None:
        key = self._key(suffix)
        raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
        if self._redis is not None:
            try:
                await self._redis.set(key, raw, ex=max(5, ttl_seconds))
                return
            except Exception:
                pass
        self._mem_cache[key] = (time.monotonic() + max(5, ttl_seconds), raw)

    async def delete(self, *suffixes: str) -> None:
        keys = [self._key(s) for s in suffixes]
        if self._redis is not None:
            try:
                if keys:
                    await self._redis.delete(*keys)
            except Exception:
                pass
        for key in keys:
            self._mem_cache.pop(key, None)

    async def check_rate_limit(
        self,
        bucket: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Sliding window rate limit. Returns (allowed, remaining)."""
        key = self._key(f"rl:{bucket}")
        now = time.time()
        window_start = now - window_seconds

        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                pipe.zremrangebyscore(key, 0, window_start)
                pipe.zadd(key, {f"{now:.6f}": now})
                pipe.zcard(key)
                pipe.expire(key, window_seconds + 2)
                results = await pipe.execute()
                count = int(results[2])
                return count <= limit, max(0, limit - count)
            except Exception:
                pass

        dq = self._mem_windows[key]
        while dq and dq[0] < window_start:
            dq.popleft()
        if len(dq) >= limit:
            return False, 0
        dq.append(now)
        return True, max(0, limit - len(dq))


_cache_service: CacheAndRateLimitService | None = None


def init_cache_service(settings: Settings | None = None) -> CacheAndRateLimitService:
    global _cache_service
    cfg = settings or get_settings()
    _cache_service = CacheAndRateLimitService(cfg.redis_url)
    return _cache_service


def get_cache_service() -> CacheAndRateLimitService:
    global _cache_service
    if _cache_service is None:
        return init_cache_service()
    return _cache_service
