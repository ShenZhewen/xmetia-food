"""Seed the v2 SSOT database from curated recipes.json and game_levels.json."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.models  # noqa: F401
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import close_engine, get_engine, get_session_factory, init_engine
from app.models.auth import User, UserIdentity
from app.models.recipe import (
    Dish,
    Ingredient,
    Recipe,
    RecipeAlias,
    RecipeIngredient,
    RecipeStep,
    RecipeTag,
    Tag,
)
from app.models.user_features import GameLevel, UserCollection

DEFAULT_GEO: dict[str, tuple[str, str, float, float, str, str]] = {
    "川菜": ("四川省", "成都市", 30.5728, 104.0668, "province", "川味代表菜品"),
    "粤菜": ("广东省", "广州市", 23.1291, 113.2644, "province", "岭南粤菜代表"),
    "湘菜": ("湖南省", "长沙市", 28.2282, 112.9388, "province", "湘味经典菜品"),
    "鲁菜": ("山东省", "济南市", 36.6512, 117.1201, "province", "齐鲁风味"),
    "苏菜": ("江苏省", "南京市", 32.0603, 118.7969, "province", "江南风味"),
    "浙菜": ("浙江省", "杭州市", 30.2741, 120.1551, "province", "浙菜代表"),
    "东北菜": ("黑龙江省", "哈尔滨市", 45.8038, 126.5349, "province", "东北家常菜"),
    "家常菜": ("全国", "全国流传", 35.8617, 104.1954, "national", "全国各地广泛流传的家常做法"),
}


def _parse_amount(amount_text: str) -> tuple[Decimal | None, str | None]:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([^\d\s（）()]+)?", amount_text or "")
    if not m:
        return None, None
    try:
        qty = Decimal(m.group(1))
    except Exception:
        qty = None
    unit = (m.group(2) or "").strip() or None
    return qty, unit


def _fingerprint(name: str, ingredients: list[dict[str, Any]], variant_key: str) -> str:
    ing_key = "|".join(sorted(str(i.get("name", "")).strip() for i in ingredients))
    raw = f"{name.strip().lower()}::{ing_key}::{variant_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def seed_database(
    db: AsyncSession,
    recipes_json_path: Path,
    game_levels_json_path: Path,
    admin_email: str | None = None,
    admin_password: str | None = None,
) -> dict[str, int]:
    recipes_payload = json.loads(recipes_json_path.read_text(encoding="utf-8"))
    raw_recipes: list[dict[str, Any]] = recipes_payload.get("recipes", [])

    tag_cache: dict[str, Tag] = {}
    ing_cache: dict[str, Ingredient] = {}
    dish_cache: dict[str, Dish] = {}
    recipe_by_legacy: dict[str, Recipe] = {}

    created_dishes = 0
    created_recipes = 0

    for item in raw_recipes:
        legacy_id = str(item["id"]).strip()
        dish_slug = str(item.get("dish_id") or legacy_id).strip()
        dish_name = str(item.get("dish_name") or item["name"]).strip()
        cuisine = str(item.get("cuisine") or "家常菜").strip()

        dish = dish_cache.get(dish_slug)
        if dish is None:
            dish = (
                await db.execute(select(Dish).where(Dish.slug == dish_slug))
            ).scalar_one_or_none()
        if dish is None:
            loc = item.get("location") or {}
            default_geo = DEFAULT_GEO.get(cuisine, DEFAULT_GEO["家常菜"])
            precision = str(loc.get("precision") or default_geo[4])
            province = str(loc.get("province") or default_geo[0])
            city = str(loc.get("city") or default_geo[1])
            lat = loc.get("latitude") if loc.get("latitude") is not None else default_geo[2]
            lng = loc.get("longitude") if loc.get("longitude") is not None else default_geo[3]
            note = str(loc.get("note") or default_geo[5])
            dish = Dish(
                slug=dish_slug,
                canonical_name=dish_name,
                summary=str(item.get("summary") or ""),
                cuisine=cuisine,
                province=province,
                city=city,
                latitude=float(lat),
                longitude=float(lng),
                geo_precision=precision,
                geo_note=note,
                aliases=list(item.get("aliases") or []),
                status="published",
            )
            db.add(dish)
            await db.flush()
            created_dishes += 1
        dish_cache[dish_slug] = dish

        existing_recipe = (
            await db.execute(select(Recipe).where(Recipe.legacy_id == legacy_id))
        ).scalar_one_or_none()
        if existing_recipe is not None:
            recipe_by_legacy[legacy_id] = existing_recipe
            continue

        variant_key = str(item.get("variant_key") or "classic").strip()
        variant_name = str(item.get("variant_name") or "经典").strip()
        published_rank = int(item.get("published_rank") or 1)
        fp = _fingerprint(item["name"], item.get("ingredients") or [], variant_key)

        recipe = Recipe(
            dish_id=dish.id,
            slug=legacy_id,
            legacy_id=legacy_id,
            variant_key=variant_key,
            variant_name=variant_name,
            published_rank=published_rank,
            review_score=Decimal(str(item.get("approval_score") or 92)),
            quality_score=Decimal(str(item.get("quality_score") or 92)),
            name=str(item["name"]).strip(),
            summary=str(item.get("summary") or ""),
            cuisine=cuisine,
            difficulty=str(item.get("difficulty") or "简单"),
            time_minutes=int(item.get("time_minutes") or 20),
            servings=int(item.get("servings") or 2),
            icon=str(item.get("icon") or "🍲"),
            tips=list(item.get("tips") or []),
            content_fingerprint=fp,
            status="published",
            source_code="curated",
            reference_url=item.get("reference_url"),
        )
        db.add(recipe)
        await db.flush()
        created_recipes += 1
        recipe_by_legacy[legacy_id] = recipe

        # Ingredients & Seasonings
        for section, key in (("main", "ingredients"), ("seasoning", "seasonings")):
            for pos, raw_ing in enumerate(item.get(key) or [], start=1):
                raw_name = str(raw_ing.get("name") or "").strip()
                if not raw_name:
                    continue
                ing_obj = ing_cache.get(raw_name)
                if ing_obj is None:
                    ing_obj = (
                        await db.execute(
                            select(Ingredient).where(Ingredient.canonical_name == raw_name)
                        )
                    ).scalar_one_or_none()
                if ing_obj is None:
                    ing_obj = Ingredient(
                        canonical_name=raw_name,
                        category="调味" if section == "seasoning" else "主料",
                    )
                    db.add(ing_obj)
                    await db.flush()
                ing_cache[raw_name] = ing_obj

                amount_text = str(raw_ing.get("amount") or "").strip()
                qty, unit = _parse_amount(amount_text)
                db.add(
                    RecipeIngredient(
                        recipe_id=recipe.id,
                        ingredient_id=ing_obj.id,
                        section=section,
                        raw_name=raw_name,
                        normalized_name=raw_name.lower(),
                        amount_text=amount_text,
                        quantity=qty,
                        unit=unit,
                        position=pos,
                    )
                )

        # Steps
        for pos, step_text in enumerate(item.get("steps") or [], start=1):
            db.add(
                RecipeStep(
                    recipe_id=recipe.id,
                    position=pos,
                    instruction=str(step_text).strip(),
                )
            )

        # Tags
        for tag_name in item.get("tags") or []:
            clean_tag = str(tag_name).strip()
            if not clean_tag:
                continue
            tag_obj = tag_cache.get(clean_tag)
            if tag_obj is None:
                tag_obj = (
                    await db.execute(select(Tag).where(Tag.name == clean_tag))
                ).scalar_one_or_none()
            if tag_obj is None:
                tag_obj = Tag(name=clean_tag)
                db.add(tag_obj)
                await db.flush()
            tag_cache[clean_tag] = tag_obj
            db.add(RecipeTag(recipe_id=recipe.id, tag_id=tag_obj.id))

        # Aliases
        for alias in item.get("aliases") or []:
            clean_alias = str(alias).strip()
            if clean_alias:
                db.add(RecipeAlias(recipe_id=recipe.id, alias=clean_alias))

    # Game levels
    created_levels = 0
    if game_levels_json_path.exists():
        levels_payload = json.loads(game_levels_json_path.read_text(encoding="utf-8"))
        for lvl in levels_payload.get("levels", []):
            rec = recipe_by_legacy.get(str(lvl.get("recipe_id") or ""))
            if rec is None:
                continue
            exists = (
                await db.execute(
                    select(GameLevel).where(
                        GameLevel.level_key == lvl["level_key"],
                        GameLevel.level_version == int(lvl.get("version") or 1),
                    )
                )
            ).scalar_one_or_none()
            if exists is not None:
                continue
            db.add(
                GameLevel(
                    level_key=lvl["level_key"],
                    recipe_id=rec.id,
                    level_version=int(lvl.get("version") or 1),
                    status=str(lvl.get("status") or "published"),
                    title=str(lvl["title"]),
                    subtitle=str(lvl.get("subtitle") or ""),
                    difficulty=str(lvl.get("difficulty") or "简单"),
                    estimated_seconds=int(lvl.get("estimated_seconds") or 180),
                    sort_order=int(lvl.get("sort_order") or 100),
                    config={"stages": lvl.get("stages", [])},
                    reviewed_by=lvl.get("reviewed_by"),
                    review_notes=str(lvl.get("review_notes") or ""),
                )
            )
            created_levels += 1

    # Optional initial admin user
    if admin_email and admin_password:
        norm = admin_email.strip().lower()
        existing_admin = (
            await db.execute(select(User).where(User.email == norm))
        ).scalar_one_or_none()
        if existing_admin is None:
            admin = User(
                email=norm,
                password_hash=hash_password(admin_password),
                display_name="灶见管理员",
                role="admin",
                status="active",
            )
            db.add(admin)
            await db.flush()
            db.add(UserIdentity(user_id=admin.id, provider="email", provider_uid=norm, meta={}))
            db.add(UserCollection(user_id=admin.id, name="默认收藏", is_default=True))

    await db.commit()
    return {
        "dishes": created_dishes,
        "recipes": created_recipes,
        "game_levels": created_levels,
    }


async def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    recipes_path = repo_root / "backend" / "data" / "recipes.json"
    levels_path = repo_root / "backend" / "data" / "game_levels.json"

    init_engine()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as db:
        summary = await seed_database(
            db,
            recipes_path,
            levels_path,
            admin_email=os.getenv("SEED_ADMIN_EMAIL"),
            admin_password=os.getenv("SEED_ADMIN_PASSWORD"),
        )
        print(f"[seed_v2] Done: {summary}")
    await close_engine()


if __name__ == "__main__":
    asyncio.run(main())
