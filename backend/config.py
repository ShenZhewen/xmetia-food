from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    redis_url: str | None
    crawler_user_agent: str
    crawler_timeout_seconds: int
    crawler_default_delay_seconds: float
    redis_cache_seconds: int

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL") or None,
            redis_url=os.getenv("REDIS_URL") or None,
            crawler_user_agent=os.getenv(
                "CRAWLER_USER_AGENT",
                "XMetaiFoodBot/0.1 (+https://github.com/ShenZhewen/xmetia-food)",
            ),
            crawler_timeout_seconds=max(
                5, int(os.getenv("CRAWLER_TIMEOUT_SECONDS", "20"))
            ),
            crawler_default_delay_seconds=max(
                0.5, float(os.getenv("CRAWLER_DEFAULT_DELAY_SECONDS", "1.0"))
            ),
            redis_cache_seconds=max(
                5, int(os.getenv("REDIS_CACHE_SECONDS", "60"))
            ),
        )
