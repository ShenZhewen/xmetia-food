"""One-time lossless ETL migration from legacy v0 PostgreSQL to v2 SSOT schema.

Usage:
    LEGACY_DATABASE_URL=postgresql://... DATABASE_URL=postgresql+asyncpg://... \
        python scripts/migrate_v0_to_v2.py
"""
from __future__ import annotations

import asyncio
import os
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row
from sqlalchemy import select

import app.models  # noqa: F401
from app.db.session import close_engine, get_session_factory, init_engine
from app.models.chat import ChatMessage, ChatSession
from app.models.ingestion import RecipeReviewRun
from app.models.recipe import (
    Dish,
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipeStep,
    RecipeTag,
    Tag,
)
from app.models.user_features import GameLevel


async def migrate(legacy_dsn: str) -> dict[str, int]:
    init_engine()
    factory = get_session_factory()
    counts = {"dishes": 0, "recipes": 0, "reviews": 0, "levels": 0, "sessions": 0, "messages": 0}

    with (
        psycopg.connect(legacy_dsn, row_factory=dict_row) as legacy_conn,
        legacy_conn.cursor() as cur,
    ):
            cur.execute("SELECT * FROM dishes ORDER BY created_at")
            legacy_dishes = cur.fetchall()
            cur.execute("SELECT * FROM recipes ORDER BY created_at")
            legacy_recipes = cur.fetchall()
            cur.execute("SELECT * FROM recipe_ingredients ORDER BY recipe_id, section, position")
            legacy_ingredients = cur.fetchall()
            cur.execute("SELECT * FROM recipe_steps ORDER BY recipe_id, position")
            legacy_steps = cur.fetchall()
            cur.execute("SELECT * FROM recipe_review_runs ORDER BY id")
            legacy_reviews = cur.fetchall()
            cur.execute("SELECT * FROM game_levels ORDER BY id")
            legacy_levels = cur.fetchall()
            cur.execute("SELECT * FROM chat_sessions ORDER BY created_at")
            legacy_sessions = cur.fetchall()
            cur.execute("SELECT * FROM chat_messages ORDER BY id")
            legacy_messages = cur.fetchall()

    async with factory() as db:
        dish_map: dict[str, Dish] = {}
        for row in legacy_dishes:
            existing = (
                await db.execute(select(Dish).where(Dish.slug == row["slug"]))
            ).scalar_one_or_none()
            if existing:
                dish_map[row["id"]] = existing
                continue
            d = Dish(
                slug=row["slug"],
                canonical_name=row["canonical_name"],
                summary=row.get("summary") or "",
                cuisine=row.get("cuisine") or "家常菜",
                province=row.get("province") or "",
                city=row.get("city") or "",
                latitude=row.get("latitude"),
                longitude=row.get("longitude"),
                geo_precision=row.get("geo_precision") or "pending",
                geo_note=row.get("geo_note") or "",
                aliases=list(row.get("aliases") or []),
                status=row.get("status") or "draft",
            )
            db.add(d)
            await db.flush()
            dish_map[row["id"]] = d
            counts["dishes"] += 1

        recipe_map: dict[str, Recipe] = {}
        tag_cache: dict[str, Tag] = {}
        for row in legacy_recipes:
            dish = dish_map.get(row["dish_id"])
            if dish is None:
                continue
            existing = (
                await db.execute(select(Recipe).where(Recipe.legacy_id == row["id"]))
            ).scalar_one_or_none()
            if existing:
                recipe_map[row["id"]] = existing
                continue
            r = Recipe(
                dish_id=dish.id,
                slug=row["id"],
                legacy_id=row["id"],
                variant_key=row.get("variant_key") or "classic",
                variant_name=row.get("variant_name") or "经典",
                published_rank=row.get("published_rank"),
                review_score=Decimal(str(row.get("review_score") or 0)),
                quality_score=Decimal(str(row.get("quality_score") or 0)),
                name=row["name"],
                summary=row.get("summary") or "",
                cuisine=row.get("cuisine") or "家常菜",
                difficulty=row.get("difficulty") or "简单",
                time_minutes=int(row.get("time_minutes") or 30),
                servings=int(row.get("servings") or 2),
                icon=row.get("icon") or "🍲",
                tips=list(row.get("tips") or []),
                content_fingerprint=row["content_fingerprint"],
                status=row.get("status") or "draft",
                source_code=row.get("source_code"),
                reference_url=row.get("reference_url"),
            )
            db.add(r)
            await db.flush()
            recipe_map[row["id"]] = r
            counts["recipes"] += 1

            for tag_name in row.get("tags") or []:
                t = tag_cache.get(tag_name)
                if t is None:
                    t = (await db.execute(select(Tag).where(Tag.name == tag_name))).scalar_one_or_none()
                if t is None:
                    t = Tag(name=tag_name)
                    db.add(t)
                    await db.flush()
                tag_cache[tag_name] = t
                db.add(RecipeTag(recipe_id=r.id, tag_id=t.id))

        ing_cache: dict[str, Ingredient] = {}
        for row in legacy_ingredients:
            rec = recipe_map.get(row["recipe_id"])
            if rec is None:
                continue
            norm_name = row["normalized_name"]
            ing = ing_cache.get(norm_name)
            if ing is None:
                ing = (
                    await db.execute(
                        select(Ingredient).where(Ingredient.canonical_name == row["raw_name"])
                    )
                ).scalar_one_or_none()
            if ing is None:
                ing = Ingredient(canonical_name=row["raw_name"])
                db.add(ing)
                await db.flush()
            ing_cache[norm_name] = ing
            db.add(
                RecipeIngredient(
                    recipe_id=rec.id,
                    ingredient_id=ing.id,
                    section=row.get("section") or "main",
                    raw_name=row["raw_name"],
                    normalized_name=norm_name,
                    amount_text=row.get("amount_text") or "",
                    quantity=row.get("quantity"),
                    unit=row.get("unit"),
                    note=row.get("note"),
                    position=int(row["position"]),
                )
            )

        for row in legacy_steps:
            rec = recipe_map.get(row["recipe_id"])
            if rec is None:
                continue
            db.add(
                RecipeStep(
                    recipe_id=rec.id,
                    position=int(row["position"]),
                    instruction=row["instruction"],
                    duration_seconds=row.get("duration_seconds"),
                    temperature_c=row.get("temperature_c"),
                    safety_note=row.get("safety_note"),
                )
            )

        for row in legacy_reviews:
            rec = recipe_map.get(row["recipe_id"])
            if rec is None:
                continue
            db.add(
                RecipeReviewRun(
                    recipe_id=rec.id,
                    dish_id=rec.dish_id,
                    reviewer_type=row["reviewer_type"],
                    reviewer_name=row["reviewer_name"],
                    reviewer_model=row.get("reviewer_model"),
                    verdict=row["verdict"],
                    scores=row.get("scores") or {},
                    rationale=row.get("rationale") or "",
                )
            )
            counts["reviews"] += 1

        for row in legacy_levels:
            rec = recipe_map.get(row["recipe_id"])
            if rec is None:
                continue
            db.add(
                GameLevel(
                    level_key=row["level_key"],
                    recipe_id=rec.id,
                    level_version=int(row["version"]),
                    status=row["status"],
                    title=row["title"],
                    subtitle=row.get("subtitle") or "",
                    difficulty=row.get("difficulty") or "简单",
                    estimated_seconds=int(row.get("estimated_seconds") or 180),
                    sort_order=int(row.get("sort_order") or 100),
                    config=row["config"],
                    reviewed_by=row.get("reviewed_by"),
                    review_notes=row.get("review_notes") or "",
                )
            )
            counts["levels"] += 1

        session_map: dict[str, ChatSession] = {}
        for row in legacy_sessions:
            cs = ChatSession(
                session_token=row["session_id"],
                title="历史对话",
                created_at=row["created_at"],
                last_seen_at=row["last_seen_at"],
            )
            db.add(cs)
            await db.flush()
            session_map[row["session_id"]] = cs
            counts["sessions"] += 1

        for row in legacy_messages:
            cs = session_map.get(row["session_id"])
            if cs is None:
                continue
            ref_ids = []
            if row.get("recipe_id") and row["recipe_id"] in recipe_map:
                ref_ids = [str(recipe_map[row["recipe_id"]].id)]
            db.add(
                ChatMessage(
                    session_id=cs.id,
                    role=row["role"],
                    content=row["content"],
                    mode=row.get("mode"),
                    referenced_recipe_ids=ref_ids,
                    created_at=row["created_at"],
                )
            )
            counts["messages"] += 1

        await db.commit()

    await close_engine()
    return counts


if __name__ == "__main__":
    dsn = os.getenv("LEGACY_DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("Please set LEGACY_DATABASE_URL to the v0 PostgreSQL connection string.")
    result = asyncio.run(migrate(dsn))
    print(f"[migrate_v0_to_v2] Migration complete: {result}")
