from __future__ import annotations

import hashlib
import json
import logging
import re
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.redis_client import CacheAndRateLimitService
from app.models.ingestion import CrawlDocument, RecipeSource, RecipeSourceLink
from app.models.recipe import (
    Dish,
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipeStep,
)

logger = logging.getLogger("xmetai.crawler")

JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
CAPTCHA_MARKERS = ("captcha", "verify you are human", "geetest", "验证码", "人机验证")


def extract_schema_org_recipe(html: str) -> dict[str, Any] | None:
    """Extract Schema.org Recipe object from HTML JSON-LD blocks."""
    for match in JSON_LD_RE.finditer(html):
        raw = match.group(1).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for node in candidates:
            if not isinstance(node, dict):
                continue
            if "@graph" in node and isinstance(node["@graph"], list):
                candidates.extend(x for x in node["@graph"] if isinstance(x, dict))
            node_type = node.get("@type")
            types = node_type if isinstance(node_type, list) else [node_type]
            if any(str(t).lower() == "recipe" for t in types):
                return node
    return None


def _parse_iso_minutes(value: Any) -> int:
    text = str(value or "")
    hours = re.search(r"(\d+)H", text)
    mins = re.search(r"(\d+)M", text)
    total = (int(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
    return max(5, total) if total > 0 else 25


def _parse_instructions(raw: Any) -> list[str]:
    if isinstance(raw, str):
        return [line.strip() for line in raw.splitlines() if line.strip()]
    steps: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.strip():
                steps.append(item.strip())
            elif isinstance(item, dict):
                text = str(item.get("text") or item.get("name") or "").strip()
                if text:
                    steps.append(text)
    return steps


class CrawlerService:
    """Polite, robots-aware async recipe crawler writing directly into v2 SSOT tables."""

    def __init__(
        self,
        db: AsyncSession,
        cache: CacheAndRateLimitService,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.cache = cache
        self.settings = settings or get_settings()

    async def is_allowed_by_robots(self, url: str) -> bool:
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        try:
            async with httpx.AsyncClient(
                timeout=10, headers={"User-Agent": self.settings.crawler_user_agent}
            ) as client:
                resp = await client.get(robots_url)
                if resp.status_code != 200:
                    return True
                rp = RobotFileParser()
                rp.parse(resp.text.splitlines())
                return rp.can_fetch(self.settings.crawler_user_agent, url)
        except Exception:
            return True

    async def crawl_recipe_url(self, url: str, *, job_id=None) -> dict[str, Any]:
        if not await self.is_allowed_by_robots(url):
            return {"status": "skipped", "reason": "disallowed_by_robots", "url": url}

        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        allowed, _ = await self.cache.check_rate_limit(f"crawl:{domain}", limit=1, window_seconds=3)
        if not allowed:
            return {"status": "rate_limited", "url": url}

        async with httpx.AsyncClient(
            timeout=self.settings.crawler_timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": self.settings.crawler_user_agent},
        ) as client:
            resp = await client.get(url)
            html = resp.text

        lower_head = html[:4000].lower()
        if any(marker in lower_head for marker in CAPTCHA_MARKERS):
            return {"status": "skipped", "reason": "captcha_or_bot_gate", "url": url}

        schema = extract_schema_org_recipe(html)
        if not schema:
            return {"status": "skipped", "reason": "no_recipe_json_ld", "url": url}

        name = str(schema.get("name") or "").strip()
        ingredients = [str(x).strip() for x in (schema.get("recipeIngredient") or []) if str(x).strip()]
        steps = _parse_instructions(schema.get("recipeInstructions"))
        if not name or len(ingredients) < 2 or len(steps) < 2:
            return {"status": "skipped", "reason": "incomplete_recipe_fields", "url": url}

        source = await self._ensure_source(domain, f"{parsed.scheme}://{domain}")
        content_hash = hashlib.sha256(html.encode("utf-8", errors="ignore")).hexdigest()
        doc = CrawlDocument(
            source_id=source.id,
            job_id=job_id,
            url=url,
            final_url=str(resp.url),
            content_hash=content_hash,
            http_status=resp.status_code,
            content_type=resp.headers.get("content-type"),
            raw_content=html[:200_000],
        )
        self.db.add(doc)
        await self.db.flush()

        fp = hashlib.sha256(
            f"{name.lower()}::{'|'.join(sorted(ingredients))}".encode()
        ).hexdigest()
        existing = (
            await self.db.execute(
                select(Recipe).where(Recipe.content_fingerprint == fp, Recipe.status != "archived")
            )
        ).scalar_one_or_none()
        if existing is not None:
            return {"status": "duplicate", "recipe_id": str(existing.id), "name": existing.name}

        dish = (
            await self.db.execute(select(Dish).where(Dish.canonical_name == name))
        ).scalar_one_or_none()
        if dish is None:
            dish_slug = f"dish-{fp[:12]}"
            dish = Dish(
                slug=dish_slug,
                canonical_name=name,
                summary=str(schema.get("description") or "")[:500],
                cuisine=str(schema.get("recipeCuisine") or "家常菜")[:64],
                geo_precision="pending",
                geo_note="自动采集入库，待考据地域归属",
                status="draft",
            )
            self.db.add(dish)
            await self.db.flush()

        recipe = Recipe(
            dish_id=dish.id,
            slug=f"crawl-{fp[:12]}",
            variant_key=f"crawl-{fp[:8]}",
            variant_name="采集候选",
            published_rank=None,
            review_score=Decimal("0"),
            quality_score=Decimal("70"),
            name=name,
            summary=str(schema.get("description") or "")[:500],
            cuisine=dish.cuisine,
            difficulty="中等",
            time_minutes=_parse_iso_minutes(schema.get("totalTime") or schema.get("cookTime")),
            servings=2,
            icon="🍲",
            tips=[],
            content_fingerprint=fp,
            status="reviewed",
            source_code=source.code,
            reference_url=str(resp.url),
        )
        self.db.add(recipe)
        await self.db.flush()

        for pos, raw_ing in enumerate(ingredients, start=1):
            ing_obj = (
                await self.db.execute(
                    select(Ingredient).where(Ingredient.canonical_name == raw_ing[:100])
                )
            ).scalar_one_or_none()
            if ing_obj is None:
                ing_obj = Ingredient(canonical_name=raw_ing[:100], category="主料")
                self.db.add(ing_obj)
                await self.db.flush()
            self.db.add(
                RecipeIngredient(
                    recipe_id=recipe.id,
                    ingredient_id=ing_obj.id,
                    section="main",
                    raw_name=raw_ing[:120],
                    normalized_name=raw_ing[:120].lower(),
                    amount_text="",
                    position=pos,
                )
            )

        for pos, step_text in enumerate(steps, start=1):
            self.db.add(RecipeStep(recipe_id=recipe.id, position=pos, instruction=step_text))

        self.db.add(
            RecipeSourceLink(
                recipe_id=recipe.id,
                source_id=source.id,
                document_id=doc.id,
                source_url=str(resp.url),
                attribution=source.name,
                license_note="reference-only",
            )
        )
        await self.db.commit()
        return {"status": "inserted", "recipe_id": str(recipe.id), "name": recipe.name}

    async def _ensure_source(self, domain: str, base_url: str) -> RecipeSource:
        code = re.sub(r"[^a-z0-9]+", "-", domain).strip("-")[:60]
        src = (
            await self.db.execute(select(RecipeSource).where(RecipeSource.domain == domain))
        ).scalar_one_or_none()
        if src is None:
            src = RecipeSource(
                code=code,
                name=domain,
                source_type="web_crawler",
                base_url=base_url,
                domain=domain,
                robots_url=f"{base_url}/robots.txt",
            )
            self.db.add(src)
            await self.db.flush()
        return src
