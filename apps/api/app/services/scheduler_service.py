from __future__ import annotations

import asyncio
import gzip
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.redis_client import CacheAndRateLimitService
from app.services.crawler_service import CrawlerService

logger = logging.getLogger("xmetai.scheduler")


@dataclass(frozen=True)
class SourceProfile:
    code: str
    domain: str
    sitemap_url: str
    url_pattern: str
    delay_seconds: int
    overseas: bool = False


# Each site gets its own independent queue & polite cooldown window.
# While one site is cooling down, async workers immediately crawl other ready sites.
DEFAULT_SOURCES: tuple[SourceProfile, ...] = (
    SourceProfile(
        code="douguo",
        domain="www.douguo.com",
        sitemap_url="https://www.douguo.com/sitemap/pc/sitemap-book1.xml.gz",
        url_pattern="/cookbook/",
        delay_seconds=12,
        overseas=False,
    ),
    SourceProfile(
        code="tiantiancaipu",
        domain="www.tiantiancaipu.com",
        sitemap_url="https://www.tiantiancaipu.com/sitemap.xml",
        url_pattern="/recipes/info-",
        delay_seconds=6,
        overseas=False,
    ),
    SourceProfile(
        code="meishichina",
        domain="home.meishichina.com",
        sitemap_url="https://home.meishichina.com/sitemap.xml",
        url_pattern="/recipe-",
        delay_seconds=8,
        overseas=False,
    ),
    SourceProfile(
        code="epicurious",
        domain="www.epicurious.com",
        sitemap_url="https://www.epicurious.com/sitemap.xml",
        url_pattern="/recipes/",
        delay_seconds=10,
        overseas=True,
    ),
)


class MultiDomainCrawlScheduler:
    """Non-blocking multi-site concurrent crawler.

    Strategy:
    - Single domain is strictly paced via per-domain Redis cooldown (`cooldown:{domain}`).
    - Across domains, all ready (non-cooling, non-circuit-open) sites run concurrently
      via `asyncio.gather`, so waiting on Site A never blocks crawling Site B / C / D.
    """

    def __init__(
        self,
        db_factory,
        cache: CacheAndRateLimitService,
        settings: Settings | None = None,
        sources: tuple[SourceProfile, ...] = DEFAULT_SOURCES,
    ) -> None:
        self.db_factory = db_factory
        self.cache = cache
        self.settings = settings or get_settings()
        self.sources = sources

    async def is_domain_ready(self, source: SourceProfile) -> bool:
        if source.overseas and not self.settings.crawl_proxy_overseas:
            return False
        cb = await self.cache.get_json(f"cb:{source.domain}")
        if cb and cb.get("failures", 0) >= CrawlerService.CIRCUIT_THRESHOLD:
            return False
        cooling = await self.cache.get_json(f"cooldown:{source.domain}")
        return cooling is None

    async def mark_domain_cooldown(self, source: SourceProfile) -> None:
        await self.cache.set_json(
            f"cooldown:{source.domain}",
            {"cooling": True},
            ttl_seconds=max(2, source.delay_seconds),
        )

    async def pop_next_url(self, source: SourceProfile) -> str | None:
        """Pop one URL from this source's Redis queue; refresh from sitemap if empty."""
        redis_client = getattr(self.cache, "_redis", None)
        if redis_client is None:
            return None
        q_key = f"{self.cache.NAMESPACE}:crawl_q:{source.code}"
        url = await redis_client.lpop(q_key)
        if url:
            return str(url)

        discovered = await self._discover_urls(source, limit=200)
        if not discovered:
            return None
        await redis_client.rpush(q_key, *discovered[1:])
        return discovered[0]

    async def _discover_urls(self, source: SourceProfile, limit: int = 200) -> list[str]:
        proxy = (
            self.settings.crawl_proxy_overseas
            if source.overseas
            else self.settings.crawl_proxy_domestic
        ) or None
        attempts = [proxy, None] if proxy else [None]
        for p in attempts:
            try:
                async with httpx.AsyncClient(
                    timeout=18,
                    follow_redirects=True,
                    proxy=p,
                    headers={"User-Agent": self.settings.crawler_user_agent},
                ) as client:
                    resp = await client.get(source.sitemap_url)
                    if resp.status_code != 200:
                        continue
                    raw = (
                        gzip.decompress(resp.content).decode("utf-8", "ignore")
                        if source.sitemap_url.endswith(".gz")
                        else resp.text
                    )
                    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", raw)
                    matched = [u for u in locs if source.url_pattern in u]
                    return matched[-limit:]
            except Exception as exc:
                logger.debug("Sitemap discovery retry for %s (proxy=%s): %s", source.code, bool(p), exc)
        return []

    async def _crawl_one_for_source(self, source: SourceProfile) -> dict[str, Any]:
        url = await self.pop_next_url(source)
        if not url:
            return {"source": source.code, "status": "empty_queue"}
        await self.mark_domain_cooldown(source)
        async with self.db_factory() as db:
            crawler = CrawlerService(db, self.cache, self.settings)
            res = await crawler.crawl_recipe_url(url)
            res["source"] = source.code
            return res

    async def run_concurrent_round(self) -> list[dict[str, Any]]:
        """Dispatch 1 URL per ready domain concurrently without ever blocking on cooldowns."""
        ready_sources = [s for s in self.sources if await self.is_domain_ready(s)]
        if not ready_sources:
            return []
        tasks = [self._crawl_one_for_source(src) for src in ready_sources]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        output: list[dict[str, Any]] = []
        for src, item in zip(ready_sources, results, strict=False):
            if isinstance(item, Exception):
                output.append({"source": src.code, "status": "error", "error": str(item)})
            else:
                output.append(item)
        return output
