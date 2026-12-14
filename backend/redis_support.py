from __future__ import annotations

import json
import math
from typing import Any


class RedisService:
    NAMESPACE = "xmetai:food"

    def __init__(self, url: str):
        try:
            import redis
        except ImportError as error:
            raise RuntimeError("Redis 驱动未安装；请安装 python3-redis") from error
        self.client = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )

    def ping(self) -> bool:
        return bool(self.client.ping())

    def cache_recipe_snapshot(
        self, recipes: list[dict[str, Any]], ttl_seconds: int
    ) -> None:
        self.client.set(
            f"{self.NAMESPACE}:cache:recipes",
            json.dumps(recipes, ensure_ascii=False, separators=(",", ":")),
            ex=max(5, ttl_seconds),
        )

    def get_recipe_snapshot(self) -> list[dict[str, Any]] | None:
        raw = self.client.get(f"{self.NAMESPACE}:cache:recipes")
        return json.loads(raw) if raw else None

    def rate_limit(self, source_code: str, delay_seconds: float) -> bool:
        """Return True when the caller must wait before making another request."""
        if delay_seconds <= 0:
            return False
        key = f"{self.NAMESPACE}:rate:{source_code}"
        acquired = self.client.set(
            key,
            "1",
            nx=True,
            ex=max(1, math.ceil(delay_seconds)),
        )
        return not bool(acquired)

    def enqueue_urls(self, urls: list[str]) -> int:
        if not urls:
            return 0
        return int(self.client.rpush(f"{self.NAMESPACE}:queue:recipes", *urls))

    def pop_url(self, timeout_seconds: int = 1) -> str | None:
        result = self.client.blpop(
            f"{self.NAMESPACE}:queue:recipes",
            timeout=max(1, timeout_seconds),
        )
        return result[1] if result else None

    def mark_seen(self, url: str) -> bool:
        return bool(self.client.sadd(f"{self.NAMESPACE}:seen:recipes", url))

    def task_state(self, job_id: str, state: dict[str, Any]) -> None:
        self.client.set(
            f"{self.NAMESPACE}:task:{job_id}",
            json.dumps(state, ensure_ascii=False),
            ex=86400,
        )
