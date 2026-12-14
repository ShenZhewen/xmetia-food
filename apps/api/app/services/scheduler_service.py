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


# Each site gets its own independent Redis queue, seen-URL dedup set,
# sitemap cursor, and polite cooldown window.
DEFAULT_SOURCES: tuple[SourceProfile, ...] = (
    SourceProfile(
        code="douguo",
        domain="www.douguo.com",
        sitemap_url="https://www.douguo.com/sitemap/pc/sitemap-book1.xml.gz",
        url_pattern="/cookbook/",
        delay_seconds=8,
        overseas=False,
    ),
    SourceProfile(
        code="thewoksoflife",
        domain="thewoksoflife.com",
        sitemap_url="https://thewoksoflife.com/post-sitemap.xml",
        url_pattern="thewoksoflife.com/",
        delay_seconds=6,
        overseas=True,
    ),
    SourceProfile(
        code="omnivorescookbook",
        domain="omnivorescookbook.com",
        sitemap_url="https://omnivorescookbook.com/post-sitemap.xml",
        url_pattern="omnivorescookbook.com/",
        delay_seconds=6,
        overseas=True,
    ),
    SourceProfile(
        code="redhousespice",
        domain="redhousespice.com",
        sitemap_url="https://redhousespice.com/post-sitemap.xml",
        url_pattern="redhousespice.com/",
        delay_seconds=6,
        overseas=True,
    ),
    SourceProfile(
        code="madewithlau",
        domain="www.madewithlau.com",
        sitemap_url="https://www.madewithlau.com/sitemap.xml",
        url_pattern="/recipes/",
        delay_seconds=8,
        overseas=True,
    ),
    SourceProfile(
        code="wokandkin",
        domain="www.wokandkin.com",
        sitemap_url="https://www.wokandkin.com/post-sitemap.xml",
        url_pattern="wokandkin.com/",
        delay_seconds=6,
        overseas=True,
    ),
    SourceProfile(
        code="epicurious",
        domain="www.epicurious.com",
        sitemap_url="https://www.epicurious.com/sitemap.xml",
        url_pattern="/recipes/",
        delay_seconds=8,
        overseas=True,
    ),
    SourceProfile(
        code="bbcgoodfood",
        domain="www.bbcgoodfood.com",
        sitemap_url="https://www.bbcgoodfood.com/sitemap.xml",
        url_pattern="/recipes/",
        delay_seconds=8,
        overseas=True,
    ),
)


class MultiDomainCrawlScheduler:
    """Non-blocking multi-site concurrent crawler with persistent URL deduplication.

    Ordering & Deduplication guarantees:
    1. Sitemap URLs are ordered newest-first (higher IDs first for better photo coverage)
       and paginated via a persistent Redis offset cursor (`crawl_cursor:{source}`).
    2. Every enqueued URL is permanently recorded in Redis Set `crawl_seen:{source}` so
       the same URL is NEVER crawled twice.
    3. Database `crawl_documents(url, content_hash)` and `recipes.content_fingerprint`
       provide 2nd and 3rd layers of permanent deduplication.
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
        self._mem_seen: dict[str, set[str]] = {}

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

    async def mark_url_seen(self, source_code: str, url: str) -> bool:
        """Return True if URL is new (not seen before), False if duplicate."""
        redis_client = getattr(self.cache, "_redis", None)
        if redis_client is not None:
            seen_key = f"{self.cache.NAMESPACE}:crawl_seen:{source_code}"
            added = await redis_client.sadd(seen_key, url)
            return bool(added)
        bucket = self._mem_seen.setdefault(source_code, set())
        if url in bucket:
            return False
        bucket.add(url)
        return True

    async def filter_unseen_urls(self, source_code: str, urls: list[str]) -> list[str]:
        fresh: list[str] = []
        for u in urls:
            if await self.mark_url_seen(source_code, u):
                fresh.append(u)
        return fresh

    async def pop_next_url(self, source: SourceProfile) -> str | None:
        """Pop one unseen URL from this source's Redis queue; advance sitemap cursor if empty."""
        redis_client = getattr(self.cache, "_redis", None)
        if redis_client is None:
            return None
        q_key = f"{self.cache.NAMESPACE}:crawl_q:{source.code}"
        url = await redis_client.lpop(q_key)
        if url:
            return str(url)

        discovered = await self._discover_next_batch(source, batch_size=200)
        fresh = await self.filter_unseen_urls(source.code, discovered)
        if not fresh:
            return None
        if len(fresh) > 1:
            await redis_client.rpush(q_key, *fresh[1:])
        return fresh[0]

    async def _discover_next_batch(self, source: SourceProfile, batch_size: int = 200) -> list[str]:
        overseas = self.settings.crawl_proxy_overseas.strip() or None
        if source.overseas:
            attempts: list[str | None] = [overseas] if overseas else [None]
        else:
            domestic = self.settings.crawl_proxy_domestic.strip() or None
            tunnel_dead = await self.cache.get_json("proxy:domestic_dead")
            attempts = []
            if domestic and not tunnel_dead:
                attempts.append(domestic)
            attempts.append(None)
            if overseas:
                attempts.append(overseas)
        matched: list[str] = []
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
                    # Handle nested sitemap index shards (e.g. epicurious / tiantiancaipu)
                    shards = [u for u in locs if u.endswith((".xml", ".xml.gz"))]
                    if shards and not any(source.url_pattern in u for u in locs):
                        cursor_state = await self.cache.get_json(f"shard_cursor:{source.code}") or {"idx": 0}
                        idx = int(cursor_state["idx"]) % len(shards)
                        await self.cache.set_json(
                            f"shard_cursor:{source.code}", {"idx": idx + 1}, ttl_seconds=86400 * 30
                        )
                        shard_resp = await client.get(shards[idx])
                        if shard_resp.status_code == 200:
                            sraw = (
                                gzip.decompress(shard_resp.content).decode("utf-8", "ignore")
                                if shards[idx].endswith(".gz")
                                else shard_resp.text
                            )
                            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sraw)
                    matched = [u for u in locs if source.url_pattern in u]
                    break
            except Exception as exc:
                logger.debug("Sitemap discovery retry for %s (proxy=%s): %s", source.code, bool(p), exc)

        if not matched:
            return []

        # Newest-first (reverse order) with persistent offset cursor
        ordered = list(reversed(matched))
        cursor_key = f"crawl_cursor:{source.code}"
        state = await self.cache.get_json(cursor_key) or {"offset": 0}
        offset = int(state.get("offset", 0))
        if offset >= len(ordered):
            return []
        batch = ordered[offset : offset + batch_size]
        await self.cache.set_json(
            cursor_key, {"offset": offset + len(batch)}, ttl_seconds=86400 * 30
        )
        return batch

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
        """Dispatch 1 unseen URL per ready domain concurrently without blocking on cooldowns."""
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
