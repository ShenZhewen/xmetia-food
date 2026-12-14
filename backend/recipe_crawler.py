from __future__ import annotations

import gzip
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

from config import Settings
from recipe_processing import build_recipe, clean_dish_name, normalize_text
from recipe_repository import PostgresRecipeWriter
from redis_support import RedisService


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    body: str
    content_type: str | None
    etag: str | None
    last_modified: str | None


class _HtmlInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.scripts: list[str] = []
        self.steps: list[str] = []
        self.h1: list[str] = []
        self.title: list[str] = []
        self._raw_target: str | None = None
        self._raw_buffer: list[str] = []
        self._heading_target: str | None = None
        self._heading_buffer: list[str] = []
        self._step_tag: str | None = None
        self._step_depth = 0
        self._step_buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        attr_map = {key.lower(): value or "" for key, value in attrs}
        if tag in {"script", "title", "h1"}:
            if tag == "script":
                self._raw_target = "script"
                self._raw_buffer = []
            else:
                self._heading_target = tag
                self._heading_buffer = []
        if self._step_tag:
            if tag == self._step_tag:
                self._step_depth += 1
            if tag == "br":
                self._step_buffer.append(" ")
            return

        classes = set(attr_map.get("class", "").split())
        is_step = (
            "stepinfo" in classes
            or "recipe-step" in classes
            or (tag == "li" and "step" in classes)
        )
        if is_step:
            self._step_tag = tag
            self._step_depth = 1
            self._step_buffer = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "script" and self._raw_target == "script":
            self.scripts.append("".join(self._raw_buffer))
            self._raw_target = None
            self._raw_buffer = []
        if self._heading_target == tag:
            text = normalize_text(" ".join(self._heading_buffer))
            if tag == "h1":
                self.h1.append(text)
            else:
                self.title.append(text)
            self._heading_target = None
            self._heading_buffer = []
        if self._step_tag and tag == self._step_tag:
            self._step_depth -= 1
            if self._step_depth == 0:
                text = normalize_text(" ".join(self._step_buffer))
                if text:
                    self.steps.append(text)
                self._step_tag = None
                self._step_buffer = []

    def handle_data(self, data: str) -> None:
        if self._raw_target == "script":
            self._raw_buffer.append(data)
        if self._heading_target:
            self._heading_buffer.append(data)
        if self._step_tag:
            self._step_buffer.append(data)


class RecipeCrawler:
    def __init__(
        self,
        writer: PostgresRecipeWriter,
        settings: Settings,
        redis_service: RedisService | None = None,
    ):
        self.writer = writer
        self.settings = settings
        self.redis_service = redis_service
        self._last_request_at: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _request(self, url: str) -> FetchResult:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.settings.crawler_user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
                "Accept-Encoding": "gzip",
                "Connection": "close",
            },
        )
        with urllib.request.urlopen(
            request, timeout=self.settings.crawler_timeout_seconds
        ) as response:
            data = response.read()
            if (
                response.headers.get("Content-Encoding", "").lower() == "gzip"
                or data[:2] == b"\x1f\x8b"
            ):
                data = gzip.decompress(data)
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                body = data.decode(charset, errors="replace")
            except LookupError:
                body = data.decode("utf-8", errors="replace")
            return FetchResult(
                url=url,
                final_url=response.geturl(),
                status=response.status,
                body=body,
                content_type=response.headers.get("Content-Type"),
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
            )

    def fetch(
        self,
        url: str,
        *,
        delay_seconds: float = 1.0,
        rate_key: str | None = None,
    ) -> FetchResult:
        domain = urlparse(url).netloc
        if self.redis_service:
            if self.redis_service.rate_limit(rate_key or domain, delay_seconds):
                time.sleep(delay_seconds)
        else:
            elapsed = time.monotonic() - self._last_request_at.get(domain, 0.0)
            if elapsed < delay_seconds:
                time.sleep(delay_seconds - elapsed)
        self._last_request_at[domain] = time.monotonic()
        return self._request(url)

    def robots_allows(self, url: str, robots_url: str | None) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        robots_url = robots_url or f"{origin}/robots.txt"
        parser = self._robots.get(origin)
        if parser is None:
            parser = urllib.robotparser.RobotFileParser()
            parser.set_url(robots_url)
            try:
                parser.read()
            except (OSError, urllib.error.URLError):
                return False
            self._robots[origin] = parser
        return parser.can_fetch(self.settings.crawler_user_agent, url)

    def sitemap_urls(self, sitemap_url: str) -> list[str]:
        result = self.fetch(sitemap_url)
        return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", result.body)

    @staticmethod
    def split_instruction_text(text: str) -> list[str]:
        value = normalize_text(text)
        if not value:
            return []
        marker = re.compile(
            r"(?:^|\s)(?:(?:\d{1,2})|[一二三四五六七八九十]+)\s*(?:[、．)）]|[.](?=\s|$))\s*"
        )
        matches = list(marker.finditer(value))
        if len(matches) < 2:
            return [value]
        steps: list[str] = []
        for index, match in enumerate(matches):
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(value)
            part = normalize_text(value[start:end]).strip("；;。 ")
            if part:
                steps.append(part)
        return steps or [value]

    @staticmethod
    def _walk_json(value: Any):
        if isinstance(value, dict):
            yield value
            for child in value.values():
                yield from RecipeCrawler._walk_json(child)
        elif isinstance(value, list):
            for child in value:
                yield from RecipeCrawler._walk_json(child)

    def parse_recipe(
        self,
        html: str,
        url: str,
        source_code: str = "douguo",
    ) -> dict[str, Any] | None:
        inspector = _HtmlInspector()
        inspector.feed(html)
        recipe_data: dict[str, Any] | None = None
        for text in inspector.scripts:
            if not text or '"@type"' not in text or "Recipe" not in text:
                continue
            try:
                payload = json.loads(text.strip())
            except json.JSONDecodeError:
                continue
            for item in self._walk_json(payload):
                raw_type = item.get("@type")
                types = raw_type if isinstance(raw_type, list) else [raw_type]
                if "Recipe" in types:
                    recipe_data = item
                    break
            if recipe_data:
                break

        name = ""
        raw_ingredients: list[str] = []
        raw_steps: list[str] = []
        keywords: list[str] = []
        if recipe_data:
            name = normalize_text(recipe_data.get("name", ""))
            ingredients = recipe_data.get("recipeIngredient") or []
            raw_ingredients = [
                normalize_text(item)
                for item in ingredients
                if isinstance(item, str)
            ]
            instructions = recipe_data.get("recipeInstructions") or []
            if isinstance(instructions, str):
                raw_steps = self.split_instruction_text(instructions)
            elif isinstance(instructions, list):
                for item in instructions:
                    if isinstance(item, str):
                        raw_steps.extend(self.split_instruction_text(item))
                    elif isinstance(item, dict):
                        raw_steps.extend(
                            self.split_instruction_text(
                                item.get("text")
                                or item.get("name")
                                or item.get("description")
                                or ""
                            )
                        )
            keyword_text = normalize_text(recipe_data.get("keywords", ""))
            keywords = [
                item.strip()
                for item in re.split(r"[,，、;；]", keyword_text)
                if item.strip()
            ]

        if not name:
            name = clean_dish_name(
                inspector.h1[0]
                if inspector.h1
                else inspector.title[0] if inspector.title else ""
            )

        if not raw_steps:
            raw_steps = list(inspector.steps)

        if not name or len(raw_ingredients) < 2 or len(raw_steps) < 2:
            return None

        identity = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
        recipe, issues = build_recipe(
            recipe_id=f"{source_code}-{identity}",
            name=name,
            raw_ingredients=raw_ingredients,
            raw_steps=raw_steps,
            source_name="豆果美食（来源收录）",
            source_url=url,
            keywords=keywords,
        )
        recipe["quality_issues"] = issues
        return recipe

    def crawl_one(
        self,
        *,
        source_code: str,
        url: str,
        min_quality_score: float = 70,
    ) -> dict[str, Any]:
        source = self.writer.source(source_code)
        job_id = self.writer.ensure_job(source["id"], url)
        self.writer.set_job_state(job_id, "running")

        if not self.robots_allows(url, source.get("robots_url")):
            self.writer.set_job_state(
                job_id, "skipped", error="robots.txt disallows this URL"
            )
            return {"status": "skipped", "url": url, "reason": "robots"}

        try:
            result = self.fetch(
                url,
                delay_seconds=float(source["crawl_delay_seconds"]),
                rate_key=source_code,
            )
            if result.status != 200:
                raise RuntimeError(f"HTTP {result.status}")
            recipe = self.parse_recipe(result.body, url, source_code)
            if recipe is None:
                raise ValueError("未解析到完整 Recipe 结构化数据")
            if recipe["quality_score"] < min_quality_score:
                raise ValueError(
                    f"质量分不足: {recipe['quality_score']} < {min_quality_score}"
                )
            duplicate_id = self.writer.find_duplicate(recipe)
            if duplicate_id:
                self.writer.set_job_state(job_id, "skipped", error=f"重复: {duplicate_id}")
                return {
                    "status": "duplicate",
                    "url": url,
                    "recipe_id": duplicate_id,
                }

            content_hash = hashlib.sha256(result.body.encode("utf-8")).hexdigest()
            document_id = self.writer.save_document(
                source_id=source["id"],
                job_id=job_id,
                url=url,
                final_url=result.final_url,
                content_hash=content_hash,
                http_status=result.status,
                raw_html=result.body,
                content_type=result.content_type,
                etag=result.etag,
                last_modified=result.last_modified,
            )
            self.writer.upsert_recipe(
                recipe,
                source_id=source["id"],
                source_code=source_code,
                source_url=url,
                document_id=document_id,
                attribution=f"{source['name']} · 原始作者与页面",
                license_policy=source["license_policy"],
                status=(
                    "published"
                    if recipe["quality_score"] >= 85
                    else "reviewed"
                ),
            )
            self.writer.set_job_state(job_id, "succeeded", http_status=result.status)
            return {
                "status": "inserted",
                "url": url,
                "recipe_id": recipe["id"],
                "name": recipe["name"],
                "quality_score": recipe["quality_score"],
            }
        except Exception as error:
            self.writer.set_job_state(job_id, "failed", error=str(error)[:1000])
            if isinstance(error, urllib.error.HTTPError) and error.code in {403, 429}:
                return {
                    "status": "throttled",
                    "url": url,
                    "reason": f"HTTP {error.code}; 已停止本轮以避免继续访问",
                }
            return {"status": "failed", "url": url, "reason": str(error)}
