"""Import open-source Chinese recipes from Anduin2017/HowToCook (Unlicense).

Usage:
    python scripts/import_howtocook.py --limit 30 --qa
    python scripts/import_howtocook.py --repo-dir /opt/howtocook --limit 100 --qa --publish
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import mimetypes
import os
import re
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.redis_client import init_cache_service
from app.db.session import close_engine, get_session_factory, init_engine
from app.models.ingestion import RecipeSource, RecipeSourceLink
from app.models.recipe import Dish, Ingredient, Recipe, RecipeIngredient, RecipeStep
from app.services.crawler_service import (
    _parse_amount_parts,
    _split_ingredient_entry,
    clean_recipe_title,
)
from app.services.ingredient_catalog import (
    find_missing_step_seasonings,
    lookup_ingredient_spec,
    strip_ingredient_modifiers,
)
from app.services.media_service import MediaService
from app.services.qa_service import AiQaService

logger = logging.getLogger("xmetai.howtocook")

REPO_URL = "https://github.com/Anduin2017/HowToCook.git"
CATEGORY_TO_CUISINE: dict[str, str] = {
    "meat_dish": "家常菜",
    "vegetable_dish": "家常菜",
    "aquatic": "家常菜",
    "breakfast": "面点小吃",
    "staple": "面点小吃",
    "soup": "汤羹粥品",
    "drink": "饮品茶饮",
    "dessert": "甜品烘焙",
    "semi-finished": "凉菜卤味",
    "condiment": "凉菜卤味",
}

MD_IMG_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _strip_md(text: str) -> str:
    text = MD_IMG_RE.sub("", text)
    text = MD_LINK_RE.sub(r"\1", text)
    text = re.sub(r"[*_`~]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_howtocook_markdown(md_text: str, category: str = "meat_dish") -> dict[str, Any] | None:
    """Parse a HowToCook Markdown recipe into structured title, ingredients, steps, and image refs."""
    lines = md_text.splitlines()
    title = ""
    sections: dict[str, list[str]] = {"intro": []}
    current = "intro"

    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("# ") and not title:
            title = clean_recipe_title(line[2:].replace("的做法", "").strip())
            continue
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)

    if not title:
        return None

    # Extract ingredients from 必备原料和工具 / 计算
    raw_ings: list[str] = []
    for sec_name, sec_lines in sections.items():
        if any(k in sec_name for k in ("原料", "食材", "计算", "配料")):
            for ln in sec_lines:
                if ln.startswith(("-", "*", "•")):
                    cleaned = _strip_md(ln.lstrip("-*• "))
                    if cleaned and not any(tool in cleaned for tool in ("锅", "刀", "砧板", "碗", "铲", "筷子", "烤箱")):
                        raw_ings.append(cleaned)

    # Extract steps & inline image paths from 操作
    steps: list[tuple[str, str | None]] = []
    for sec_name, sec_lines in sections.items():
        if any(k in sec_name for k in ("操作", "步骤", "做法")):
            for ln in sec_lines:
                if not ln:
                    continue
                img_m = MD_IMG_RE.search(ln)
                img_rel = img_m.group(1).strip() if img_m else None
                cleaned = _strip_md(re.sub(r"^\d+[.、)\s]+|^[-*•]\s+", "", ln))
                if len(cleaned) >= 4:
                    steps.append((cleaned, img_rel))
                elif img_rel and steps and steps[-1][1] is None:
                    steps[-1] = (steps[-1][0], img_rel)

    if len(raw_ings) < 2 or len(steps) < 2:
        return None

    # Extract cover image if referenced in intro or anywhere in doc
    all_imgs = MD_IMG_RE.findall(md_text)
    cover_rel = all_imgs[0].strip() if all_imgs else None

    intro_text = " ".join(_strip_md(x) for x in sections.get("intro", []) if x and not x.startswith("!"))
    summary = intro_text[:200] if intro_text else f"{title}，来自 HowToCook 开源量化菜谱指南。"

    tips: list[str] = []
    for sec_name, sec_lines in sections.items():
        if any(k in sec_name for k in ("附加", "提示", "注意")):
            for ln in sec_lines:
                cleaned = _strip_md(ln.lstrip("-*• "))
                if len(cleaned) >= 5:
                    tips.append(cleaned[:200])

    return {
        "name": title,
        "summary": summary,
        "cuisine": CATEGORY_TO_CUISINE.get(category, "家常菜"),
        "raw_ingredients": raw_ings,
        "steps": steps,
        "tips": tips[:5],
        "cover_rel": cover_rel,
    }


def ensure_repo(repo_dir: Path, proxy_url: str | None = None) -> Path:
    env = os.environ.copy()
    if proxy_url:
        env["HTTPS_PROXY"] = proxy_url
        env["HTTP_PROXY"] = proxy_url
    if (repo_dir / ".git").exists():
        subprocess.run(["git", "-C", str(repo_dir), "pull", "--ff-only"], env=env, check=False)
    else:
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--depth", "1", REPO_URL, str(repo_dir)],
            env=env,
            check=True,
        )
    return repo_dir


async def _store_local_photo(media: MediaService, path: Path) -> Any:
    if not path.exists() or not path.is_file():
        return None
    ctype = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    if not ctype.startswith("image/"):
        return None
    data = path.read_bytes()
    if not data:
        return None
    asset = await media.store_upload(filename=path.name, content_type=ctype, data=data)
    return asset.id


async def import_repository(
    *,
    repo_dir: Path,
    limit: int,
    run_qa: bool,
    auto_publish: bool,
) -> dict[str, int]:
    settings = get_settings()
    configure_logging(settings.log_level)
    ensure_repo(repo_dir, settings.crawl_proxy_overseas or None)

    init_engine(settings)
    cache = init_cache_service(settings)
    await cache.connect()
    factory = get_session_factory()

    dishes_root = repo_dir / "dishes"
    md_files = sorted(dishes_root.rglob("*.md"))
    stats = {"scanned": 0, "inserted": 0, "duplicate": 0, "skipped": 0, "qa_passed": 0, "published": 0}

    async with factory() as db:
        source = (
            await db.execute(select(RecipeSource).where(RecipeSource.code == "howtocook"))
        ).scalar_one_or_none()
        if source is None:
            source = RecipeSource(
                code="howtocook",
                name="HowToCook 开源菜谱",
                source_type="local_archive",
                base_url="https://github.com/Anduin2017/HowToCook",
                domain="github.com/Anduin2017/HowToCook",
                license_policy="Unlicense",
                terms_url="https://github.com/Anduin2017/HowToCook/blob/master/LICENSE",
            )
            db.add(source)
            await db.flush()

        media = MediaService(db, settings)
        qa = AiQaService(db, cache, settings)

        for md_path in md_files:
            if stats["inserted"] >= limit:
                break
            if md_path.name.lower() == "readme.md":
                continue
            stats["scanned"] += 1
            rel_parts = md_path.relative_to(dishes_root).parts
            category = rel_parts[0] if len(rel_parts) >= 2 else "meat_dish"

            parsed = parse_howtocook_markdown(md_path.read_text(encoding="utf-8", errors="ignore"), category)
            if not parsed:
                stats["skipped"] += 1
                continue

            parsed_ings: list[tuple[str, str, str]] = []
            for raw_i in parsed["raw_ingredients"]:
                parsed_ings.extend(_split_ingredient_entry(raw_i))
            if len(parsed_ings) < 2:
                stats["skipped"] += 1
                continue

            missing_seas = find_missing_step_seasonings(
                [s[0] for s in parsed["steps"]],
                [x[0] for x in parsed_ings],
            )
            for m_name in missing_seas:
                parsed_ings.append((m_name, "", "seasoning"))

            fp = hashlib.sha256(
                f"{parsed['name'].lower()}::{'|'.join(sorted(x[0] for x in parsed_ings))}".encode()
            ).hexdigest()
            existing = (
                await db.execute(
                    select(Recipe).where(Recipe.content_fingerprint == fp, Recipe.status != "archived")
                )
            ).scalar_one_or_none()
            if existing is not None:
                stats["duplicate"] += 1
                continue

            try:
                # Resolve real cover photo from Markdown reference or sibling jpg/png in dish folder
                cover_media_id = None
                if parsed["cover_rel"] and not parsed["cover_rel"].startswith("http"):
                    cover_media_id = await _store_local_photo(media, (md_path.parent / parsed["cover_rel"]).resolve())
                if cover_media_id is None:
                    for cand in sorted(md_path.parent.glob("*")):
                        if cand.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                            cover_media_id = await _store_local_photo(media, cand)
                            if cover_media_id:
                                break

                dish = (
                    await db.execute(select(Dish).where(Dish.canonical_name == parsed["name"]))
                ).scalar_one_or_none()
                if dish is None:
                    dish = Dish(
                        slug=f"htc-{fp[:12]}",
                        canonical_name=parsed["name"],
                        summary=parsed["summary"],
                        cuisine=parsed["cuisine"],
                        geo_precision="pending",
                        geo_note="HowToCook 开源菜谱，待 AI 考据地域",
                        cover_media_id=cover_media_id,
                        status="draft",
                    )
                    db.add(dish)
                    await db.flush()

                gh_rel = md_path.relative_to(repo_dir).as_posix()
                ref_url = f"https://github.com/Anduin2017/HowToCook/blob/master/{gh_rel}"
                recipe = Recipe(
                    dish_id=dish.id,
                    slug=f"htc-{fp[:12]}",
                    variant_key=f"htc-{fp[:8]}",
                    variant_name="HowToCook 开源版",
                    published_rank=None,
                    review_score=Decimal("0"),
                    quality_score=Decimal("82" if cover_media_id else "76"),
                    name=parsed["name"],
                    summary=parsed["summary"],
                    cuisine=parsed["cuisine"],
                    difficulty="简单",
                    time_minutes=25,
                    servings=2,
                    icon="🍳",
                    tips=parsed["tips"],
                    content_fingerprint=fp,
                    status="reviewed",
                    source_code="howtocook",
                    reference_url=ref_url,
                    cover_media_id=cover_media_id,
                )
                db.add(recipe)
                await db.flush()

                sec_pos = {"main": 0, "seasoning": 0}
                for ing_name, ing_amt, section in parsed_ings:
                    sec_pos[section] += 1
                    clean_ing, modifier = strip_ingredient_modifiers(ing_name)
                    spec = lookup_ingredient_spec(clean_ing)
                    canon_name = spec.canonical_name if spec else clean_ing[:100]
                    ing_obj = (
                        await db.execute(select(Ingredient).where(Ingredient.canonical_name == canon_name))
                    ).scalar_one_or_none()
                    qty, unit = _parse_amount_parts(ing_amt)
                    note = modifier or None
                    db.add(
                        RecipeIngredient(
                            recipe_id=recipe.id,
                            ingredient_id=ing_obj.id if ing_obj is not None else None,
                            section=section,
                            raw_name=canon_name[:120],
                            normalized_name=canon_name.lower(),
                            amount_text=ing_amt[:80],
                            quantity=qty,
                            unit=unit[:32] if unit else None,
                            note=note[:160] if note else None,
                            position=sec_pos[section],
                        )
                    )

                for pos, (step_text, step_img_rel) in enumerate(parsed["steps"], start=1):
                    step_media_id = None
                    if step_img_rel and not step_img_rel.startswith("http"):
                        step_media_id = await _store_local_photo(media, (md_path.parent / step_img_rel).resolve())
                    db.add(
                        RecipeStep(
                            recipe_id=recipe.id,
                            position=pos,
                            instruction=step_text,
                            media_id=step_media_id,
                        )
                    )

                db.add(
                    RecipeSourceLink(
                        recipe_id=recipe.id,
                        source_id=source.id,
                        source_url=ref_url,
                        attribution="Anduin2017/HowToCook",
                        license_note="Unlicense (Open Source)",
                    )
                )
                await db.commit()
                stats["inserted"] += 1
                logger.info("[IMPORTED] %s (cover=%s)", recipe.name, cover_media_id is not None)
            except Exception as exc:
                await db.rollback()
                stats["skipped"] += 1
                logger.warning("[IMPORT_ERR] %s: %s", md_path.name, exc)
                continue

            if run_qa and settings.deepseek_configured:
                try:
                    qa_res = await qa.inspect_recipe(recipe.id, apply_changes=True)
                    if qa_res.get("passed") and qa_res.get("verdict") == "approve":
                        stats["qa_passed"] += 1
                        if auto_publish:
                            rec = (
                                await db.execute(
                                    select(Recipe)
                                    .where(Recipe.id == recipe.id)
                                    .options(selectinload(Recipe.dish))
                                )
                            ).scalar_one()
                            used_ranks = {
                                r[0]
                                for r in (
                                    await db.execute(
                                        select(Recipe.published_rank).where(
                                            Recipe.dish_id == rec.dish_id,
                                            Recipe.status == "published",
                                            Recipe.published_rank.is_not(None),
                                        )
                                    )
                                ).all()
                            }
                            next_rank = next((rk for rk in (1, 2, 3, 4) if rk not in used_ranks), None)
                            if next_rank is not None:
                                if rec.dish:
                                    if rec.dish.geo_precision == "pending" or not rec.dish.province:
                                        rec.dish.province = "江南"
                                        rec.dish.city = "江浙风味"
                                        rec.dish.latitude = 30.2741
                                        rec.dish.longitude = 120.1551
                                        rec.dish.geo_precision = "province"
                                    rec.dish.status = "published"
                                rec.status = "published"
                                rec.published_rank = next_rank
                                await db.commit()
                                await cache.delete(
                                    f"recipe:detail:{rec.slug}",
                                    f"recipe:detail:{rec.id}",
                                    "stats:overview",
                                    "map:regions",
                                )
                                stats["published"] += 1
                                logger.info(
                                    "[PUBLISHED] %s (rank=%s, %s分) -> /recipes/%s",
                                    rec.name,
                                    next_rank,
                                    rec.review_score,
                                    rec.slug,
                                )
                except Exception as exc:
                    await db.rollback()
                    logger.warning("[QA_ERR] %s: %s", parsed["name"], exc)

    await cache.close()
    await close_engine()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Import HowToCook open-source Chinese recipes")
    parser.add_argument("--repo-dir", default="/opt/howtocook")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--qa", action="store_true", help="Run DeepSeek AI QA after import")
    parser.add_argument("--publish", action="store_true", help="Auto-publish QA-approved recipes")
    args = parser.parse_args()
    result = asyncio.run(
        import_repository(
            repo_dir=Path(args.repo_dir),
            limit=args.limit,
            run_qa=args.qa,
            auto_publish=args.publish,
        )
    )
    print("HOWTOCOOK_IMPORT_SUMMARY:", result)


if __name__ == "__main__":
    main()
