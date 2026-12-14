from __future__ import annotations

import hashlib
import html as html_lib
import json
import logging
import re
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import urljoin, urlparse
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
from app.services.ingredient_catalog import (
    COMPOUND_INGREDIENT_SPLITS,
    find_missing_step_seasonings,
    lookup_ingredient_spec,
    strip_ingredient_modifiers,
)
from app.services.media_service import MediaService

logger = logging.getLogger("xmetai.crawler")

JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
OG_IMAGE_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
STEP_IMG_RE = re.compile(
    r'<img[^>]+(?:data-original|data-src|src)=["\']([^"\']+)["\'][^>]*>',
    re.IGNORECASE,
)
TAG_STRIP_RE = re.compile(r"<[^>]+>")
TITLE_PREFIX_RE = re.compile(
    r"^(?:【[^】]+】|\[[^\]]+\]|（[^）]+）|\([^)]+\)|早餐之|家常版|秘制|超好吃的|超下饭的|零失败)+\s*"
)
CAPTCHA_MARKERS = ("captcha", "verify you are human", "geetest", "验证码", "人机验证")


def clean_recipe_title(raw_title: str) -> str:
    cleaned = TITLE_PREFIX_RE.sub("", raw_title.strip()).strip()
    return cleaned or raw_title.strip()


def _clean_html_text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(TAG_STRIP_RE.sub(" ", fragment))).strip()


def extract_douguo_html_recipe(html: str, base_url: str = "") -> dict[str, Any] | None:
    """Fallback HTML DOM parser for douguo.com recipe pages (with real cover & step photos)."""
    h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
    if not h1_match:
        return None
    name = _clean_html_text(h1_match.group(1))
    if not name:
        return None

    # Cover image: banner img or data-origin (ignore cookno.jpg placeholder)
    cover_url: str | None = None
    banner_match = re.search(r'id=["\']banner["\'][^>]*>(.*?)</div>', html, re.S | re.I)
    if banner_match:
        for attr in (r'data-origin=["\']([^"\']+)["\']', r'src=["\']([^"\']+)["\']'):
            m = re.search(attr, banner_match.group(1), re.I)
            if m and "cookno.jpg" not in m.group(1):
                cover_url = urljoin(base_url, m.group(1).strip())
                break
    if not cover_url:
        og = OG_IMAGE_RE.search(html)
        if og and "cookno.jpg" not in og.group(1):
            cover_url = urljoin(base_url, og.group(1).strip())

    # Ingredients from <table class="retamr"> (keep name & amount cleanly separated)
    ingredients: list[dict[str, str]] = []
    table_match = re.search(r'<table[^>]*class=["\'][^"\']*retamr[^"\']*["\'][^>]*>(.*?)</table>', html, re.S | re.I)
    if table_match:
        for td in re.findall(r"<td[^>]*>(.*?)</td>", table_match.group(1), re.S | re.I):
            name_m = re.search(r'class=["\'][^"\']*scname[^"\']*["\'][^>]*>(.*?)</span>', td, re.S | re.I)
            num_m = re.search(r'class=["\'][^"\']*scnum[^"\']*["\'][^>]*>(.*?)</span>', td, re.S | re.I)
            ing_name = _clean_html_text(name_m.group(1)) if name_m else ""
            ing_amt = _clean_html_text(num_m.group(1)) if num_m else ""
            if ing_name:
                ingredients.append({"name": ing_name, "amount": ing_amt})

    # Steps & step images from <div class="stepcont ...">
    instructions: list[dict[str, Any]] = []
    for block in re.findall(
        r'<div[^>]*class=["\'][^"\']*stepcont[^"\']*["\'][^>]*>(.*?)</div>\s*</div>',
        html,
        re.S | re.I,
    ):
        info_m = re.search(r'<div[^>]*class=["\'][^"\']*stepinfo[^"\']*["\'][^>]*>(.*)', block, re.S | re.I)
        if not info_m:
            continue
        raw_info = re.sub(r"<p[^>]*>\s*步骤\s*\d+\s*</p>", "", info_m.group(1), flags=re.S | re.I)
        text = _clean_html_text(raw_info)
        if not text:
            continue
        step_img: str | None = None
        for attr in (r'data-origin=["\']([^"\']+)["\']', r'data-original=["\']([^"\']+)["\']', r'<img[^>]+src=["\']([^"\']+)["\']'):
            im = re.search(attr, block, re.I)
            if im and "cookno.jpg" not in im.group(1):
                step_img = urljoin(base_url, im.group(1).strip())
                break
        instructions.append({"text": text, "image": step_img})

    if len(ingredients) < 2 or len(instructions) < 2:
        return None

    desc_m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
    return {
        "name": name,
        "description": html_lib.unescape(desc_m.group(1)).strip() if desc_m else f"{name}的家常做法。",
        "recipeCuisine": "家常菜",
        "image": cover_url,
        "recipeIngredient": ingredients,
        "recipeInstructions": instructions,
    }
DOMESTIC_DOMAINS = (
    "douguo.com",
    "tiantiancaipu.com",
    "xiachufang.com",
    "meishichina.com",
    "meishij.net",
)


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


def _extract_image_url(raw: Any, base_url: str = "") -> str | None:
    if not raw:
        return None
    if isinstance(raw, str):
        url = raw.strip()
        return urljoin(base_url, url) if url else None
    if isinstance(raw, list):
        for item in raw:
            found = _extract_image_url(item, base_url)
            if found:
                return found
    if isinstance(raw, dict):
        for key in ("url", "contentUrl", "@id"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                return urljoin(base_url, val.strip())
    return None


SEASONING_KEYWORDS = (
    "盐", "糖", "生抽", "老抽", "酱油", "醋", "料酒", "豆瓣", "蚝油", "淀粉",
    "花椒", "胡椒", "鸡精", "味精", "香油", "麻油", "辣椒油", "葱", "姜", "蒜",
    "八角", "桂皮", "香叶", "干辣椒", "食用油", "植物油", "黄酒", "白酒", "十三香",
)


def _parse_amount_parts(amount_text: str) -> tuple[Decimal | None, str | None]:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([^\d\s（）()]+)?", amount_text or "")
    if not m:
        return None, None
    try:
        qty = Decimal(m.group(1))
    except Exception:
        qty = None
    unit = (m.group(2) or "").strip() or None
    return qty, unit


def _split_ingredient_entry(raw: Any) -> list[tuple[str, str, str]]:
    """Split compound ingredients (e.g. 葱姜蒜) and separate name/amount/section cleanly."""
    if isinstance(raw, dict):
        name = str(raw.get("name") or "").strip()
        amount = str(raw.get("amount") or "").strip()
    else:
        text = str(raw or "").strip()
        m = re.match(
            r"^(.+?)\s+(\d+(?:\.\d+)?\s*\S*|适量|少许|若干|半个|半根|半颗|一小把|一大把|一撮)$",
            text,
        )
        if m:
            name, amount = m.group(1).strip(), m.group(2).strip()
        else:
            name, amount = text, ""
    if not name:
        return []

    # Immediately split compound names like 葱姜蒜 -> 小葱, 姜, 大蒜 at crawl time
    if name in COMPOUND_INGREDIENT_SPLITS:
        return [(sub, amount, "seasoning") for sub in COMPOUND_INGREDIENT_SPLITS[name]]

    spec = lookup_ingredient_spec(name)
    if spec and spec.category in ("调味", "香辛料"):
        section = "seasoning"
    else:
        section = "seasoning" if any(k in name for k in SEASONING_KEYWORDS) else "main"
    return [(name, amount, section)]
def _parse_iso_minutes(value: Any) -> int:
    text = str(value or "")
    hours = re.search(r"(\d+)H", text)
    mins = re.search(r"(\d+)M", text)
    total = (int(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
    return max(5, total) if total > 0 else 25


def _parse_instructions_with_images(raw: Any, base_url: str = "") -> list[tuple[str, str | None]]:
    if isinstance(raw, str):
        return [(line.strip(), None) for line in raw.splitlines() if line.strip()]
    steps: list[tuple[str, str | None]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.strip():
                steps.append((item.strip(), None))
            elif isinstance(item, dict):
                text = str(item.get("text") or item.get("name") or "").strip()
                img = _extract_image_url(item.get("image"), base_url)
                if text:
                    steps.append((text, img))
    return steps


class CrawlerService:
    """Polite, proxy-aware, circuit-breaking async recipe crawler with image extraction."""

    CIRCUIT_THRESHOLD = 5
    CIRCUIT_TTL_SECONDS = 1800

    def __init__(
        self,
        db: AsyncSession,
        cache: CacheAndRateLimitService,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.cache = cache
        self.settings = settings or get_settings()
        self.media_service = MediaService(db, self.settings)

    def _select_proxy(self, domain: str) -> str | None:
        is_domestic = any(domain.endswith(d) for d in DOMESTIC_DOMAINS) or domain.endswith(".cn")
        if is_domestic:
            return self.settings.crawl_proxy_domestic.strip() or None
        return self.settings.crawl_proxy_overseas.strip() or None

    async def _is_circuit_open(self, domain: str) -> bool:
        state = await self.cache.get_json(f"cb:{domain}")
        return bool(state and state.get("failures", 0) >= self.CIRCUIT_THRESHOLD)

    async def _record_domain_failure(self, domain: str) -> None:
        state = await self.cache.get_json(f"cb:{domain}") or {"failures": 0}
        state["failures"] = int(state.get("failures", 0)) + 1
        await self.cache.set_json(f"cb:{domain}", state, ttl_seconds=self.CIRCUIT_TTL_SECONDS)

    async def _reset_domain_circuit(self, domain: str) -> None:
        await self.cache.delete(f"cb:{domain}")

    async def _get_proxy_candidates(self, domain: str) -> list[str | None]:
        """Return ordered proxy attempts. If domestic tunnel expired, auto-skip to direct -> Mihomo."""
        is_domestic = any(domain.endswith(d) for d in DOMESTIC_DOMAINS) or domain.endswith(".cn")
        overseas = self.settings.crawl_proxy_overseas.strip() or None
        if not is_domestic:
            return [overseas] if overseas else [None]

        domestic = self.settings.crawl_proxy_domestic.strip() or None
        tunnel_dead = await self.cache.get_json("proxy:domestic_dead")
        attempts: list[str | None] = []
        if domestic and not tunnel_dead:
            attempts.append(domestic)
        attempts.append(None)  # Direct server IP
        if overseas:
            attempts.append(overseas)  # Permanent Mihomo fallback
        return attempts

    async def _mark_domestic_tunnel_failure(self) -> None:
        state = await self.cache.get_json("proxy:domestic_fail_cnt") or {"n": 0}
        state["n"] = int(state.get("n", 0)) + 1
        await self.cache.set_json("proxy:domestic_fail_cnt", state, ttl_seconds=600)
        if state["n"] >= 2:
            logger.warning("Domestic IP tunnel appears expired/unreachable; switching to direct IP / Mihomo for 30m")
            await self.cache.set_json("proxy:domestic_dead", {"dead": True}, ttl_seconds=1800)

    async def _fetch_url(self, url: str, domain: str) -> httpx.Response:
        attempts = await self._get_proxy_candidates(domain)
        domestic = self.settings.crawl_proxy_domestic.strip() or None
        last_exc: Exception | None = None
        for idx, p in enumerate(attempts):
            try:
                async with httpx.AsyncClient(
                    timeout=self.settings.crawler_timeout_seconds,
                    follow_redirects=True,
                    proxy=p,
                    headers={"User-Agent": self.settings.crawler_user_agent},
                ) as client:
                    resp = await client.get(url)
                    if p == domestic and resp.status_code in (407, 502, 503):
                        await self._mark_domestic_tunnel_failure()
                        continue
                    if resp.status_code in (403, 429) and idx < len(attempts) - 1:
                        continue
                    return resp
            except Exception as exc:
                last_exc = exc
                if p == domestic:
                    await self._mark_domestic_tunnel_failure()
        raise RuntimeError(f"抓取失败 ({url}): {last_exc}")

    async def _download_image_asset(self, img_url: str | None, domain: str) -> uuid.UUID | None:
        if not img_url or not img_url.startswith(("http://", "https://")):
            return None
        try:
            resp = await self._fetch_url(img_url, domain)
            if resp.status_code != 200 or not resp.content:
                return None
            ctype = (resp.headers.get("content-type") or "image/jpeg").split(";")[0].strip()
            if not ctype.startswith("image/"):
                return None
            filename = urlparse(img_url).path.rsplit("/", 1)[-1] or "recipe.jpg"
            asset = await self.media_service.store_upload(
                filename=filename,
                content_type=ctype,
                data=resp.content,
            )
            return asset.id
        except Exception as exc:
            logger.debug("Skipping image download %s: %s", img_url, exc)
            return None

    async def is_allowed_by_robots(self, url: str) -> bool:
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        try:
            resp = await self._fetch_url(robots_url, parsed.netloc.lower())
            if resp.status_code != 200:
                return True
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            return rp.can_fetch(self.settings.crawler_user_agent, url)
        except Exception:
            return True

    async def crawl_recipe_url(self, url: str, *, job_id=None) -> dict[str, Any]:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()

        if await self._is_circuit_open(domain):
            return {"status": "skipped", "reason": "domain_circuit_open", "url": url}

        if not await self.is_allowed_by_robots(url):
            return {"status": "skipped", "reason": "disallowed_by_robots", "url": url}

        allowed, _ = await self.cache.check_rate_limit(f"crawl:{domain}", limit=1, window_seconds=3)
        if not allowed:
            return {"status": "rate_limited", "url": url}

        try:
            resp = await self._fetch_url(url, domain)
        except Exception as exc:
            await self._record_domain_failure(domain)
            return {"status": "failed", "reason": str(exc), "url": url}

        if resp.status_code >= 400:
            await self._record_domain_failure(domain)
            return {"status": "skipped", "reason": f"http_{resp.status_code}", "url": url}

        html = resp.text
        lower_head = html[:4000].lower()
        if any(marker in lower_head for marker in CAPTCHA_MARKERS):
            await self._record_domain_failure(domain)
            return {"status": "skipped", "reason": "captcha_or_bot_gate", "url": url}

        await self._reset_domain_circuit(domain)
        final_url = str(resp.url)
        schema = extract_schema_org_recipe(html) or extract_douguo_html_recipe(html, final_url)
        if not schema:
            return {"status": "skipped", "reason": "no_recipe_data", "url": url}

        name = clean_recipe_title(str(schema.get("name") or ""))
        raw_ingredients = [x for x in (schema.get("recipeIngredient") or []) if x]
        parsed_ingredients: list[tuple[str, str, str]] = []
        for entry in raw_ingredients:
            parsed_ingredients.extend(_split_ingredient_entry(entry))
        steps_with_imgs = _parse_instructions_with_images(schema.get("recipeInstructions"), final_url)
        if not name or len(parsed_ingredients) < 2 or len(steps_with_imgs) < 2:
            return {"status": "skipped", "reason": "incomplete_recipe_fields", "url": url}

        # Backfill any core seasonings mentioned in steps but omitted in source prep list
        missing_seas = find_missing_step_seasonings(
            [s[0] for s in steps_with_imgs],
            [x[0] for x in parsed_ingredients],
        )
        for m_name in missing_seas:
            parsed_ingredients.append((m_name, "", "seasoning"))

        source = await self._ensure_source(domain, f"{parsed.scheme}://{domain}")
        content_hash = hashlib.sha256(html.encode("utf-8", errors="ignore")).hexdigest()
        doc = CrawlDocument(
            source_id=source.id,
            job_id=job_id,
            url=url,
            final_url=final_url,
            content_hash=content_hash,
            http_status=resp.status_code,
            content_type=resp.headers.get("content-type"),
            raw_content=html[:200_000],
        )
        self.db.add(doc)
        await self.db.flush()

        fp = hashlib.sha256(
            f"{name.lower()}::{'|'.join(sorted(x[0] for x in parsed_ingredients))}".encode()
        ).hexdigest()
        existing = (
            await self.db.execute(
                select(Recipe).where(Recipe.content_fingerprint == fp, Recipe.status != "archived")
            )
        ).scalar_one_or_none()
        if existing is not None:
            return {"status": "duplicate", "recipe_id": str(existing.id), "name": existing.name}

        # Best-effort real cover & step images from JSON-LD or og:image (never AI-generated)
        cover_url = _extract_image_url(schema.get("image"), final_url)
        if not cover_url:
            og_match = OG_IMAGE_RE.search(html)
            if og_match:
                cover_url = urljoin(final_url, og_match.group(1).strip())
        cover_media_id = await self._download_image_asset(cover_url, domain)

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
                cover_media_id=cover_media_id,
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
            quality_score=Decimal("78" if cover_media_id else "70"),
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
            reference_url=final_url,
            cover_media_id=cover_media_id,
        )
        self.db.add(recipe)
        await self.db.flush()

        section_pos = {"main": 0, "seasoning": 0}
        for ing_name, ing_amt, section in parsed_ingredients:
            section_pos[section] += 1
            clean_ing, modifier = strip_ingredient_modifiers(ing_name)
            spec = lookup_ingredient_spec(clean_ing)
            canon_name = spec.canonical_name if spec else clean_ing[:100]
            ing_obj = (
                await self.db.execute(
                    select(Ingredient).where(Ingredient.canonical_name == canon_name)
                )
            ).scalar_one_or_none()
            if ing_obj is None:
                ing_obj = Ingredient(
                    canonical_name=canon_name,
                    category=(spec.category if spec else ("调味" if section == "seasoning" else "主料")),
                    nutrition_per_100g={"review_status": "pending"},
                )
                self.db.add(ing_obj)
                await self.db.flush()
            qty, unit = _parse_amount_parts(ing_amt)
            note_parts = [p for p in (modifier, spec.reference_guide if (spec and not qty) else None) if p]
            ref_note = " · ".join(note_parts) if note_parts else None
            self.db.add(
                RecipeIngredient(
                    recipe_id=recipe.id,
                    ingredient_id=ing_obj.id,
                    section=section,
                    raw_name=canon_name[:120],
                    normalized_name=canon_name.lower(),
                    amount_text=ing_amt[:80],
                    quantity=qty,
                    unit=unit,
                    note=ref_note[:160] if ref_note else None,
                    position=section_pos[section],
                )
            )

        step_img_count = 0
        for pos, (step_text, step_img_url) in enumerate(steps_with_imgs, start=1):
            step_media_id = await self._download_image_asset(step_img_url, domain)
            if step_media_id:
                step_img_count += 1
            self.db.add(
                RecipeStep(
                    recipe_id=recipe.id,
                    position=pos,
                    instruction=step_text,
                    media_id=step_media_id,
                )
            )

        self.db.add(
            RecipeSourceLink(
                recipe_id=recipe.id,
                source_id=source.id,
                document_id=doc.id,
                source_url=final_url,
                attribution=source.name,
                license_note="reference-only",
            )
        )
        await self.db.commit()
        return {
            "status": "inserted",
            "recipe_id": str(recipe.id),
            "name": recipe.name,
            "has_cover_image": cover_media_id is not None,
            "step_images_saved": step_img_count,
        }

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
