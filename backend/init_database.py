from __future__ import annotations

import argparse
from pathlib import Path

from config import Settings
from game_levels import load_level_catalog
from game_repository import GameLevelSeedRepository
from postgres_store import Database
from recipe_repository import PostgresRecipeWriter
from recipe_store import RecipeStore


BASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = BASE_DIR.parent / "db" / "schema.sql"


def seed_curated(writer: PostgresRecipeWriter) -> int:
    catalog = RecipeStore(BASE_DIR / "data" / "recipes.json")
    source_id = int(writer.source("curated")["id"])
    inserted = 0
    for recipe in catalog.all_variants():
        existed = writer.find_duplicate(recipe) is not None
        dish_id = writer.upsert_recipe(
            recipe,
            source_id=source_id,
            source_code="curated",
            source_url=recipe.get("reference_url", ""),
            document_id=None,
            attribution="人工审核的初始精选菜谱",
            license_policy="curated",
            status="published",
        )
        writer.record_review_run(
            recipe_id=recipe["id"],
            dish_id=dish_id,
            reviewer_type="editorial",
            reviewer_name="灶见编辑规范 v1",
            verdict="approve",
            scores={
                "editorial_baseline": recipe.get("approval_score", 0),
                "regional_provenance": "reviewed",
            },
            rationale=(
                "初始人工精选，已核对食材、步骤与地域展示口径；"
                "后续由 AI 审核补充共识度、完整性与安全性评分。"
            ),
        )
        if not existed:
            inserted += 1
    return inserted


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化 PostgreSQL 菜谱库")
    parser.add_argument("--schema-only", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    if not settings.database_url:
        raise SystemExit("DATABASE_URL 未配置")
    database = Database(settings.database_url)
    if not database.ping():
        raise SystemExit("PostgreSQL 连接失败")

    writer = PostgresRecipeWriter(database)
    writer.apply_schema(SCHEMA_PATH)
    print("schema: ok")
    if not args.schema_only:
        with database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO recipe_sources (
                        code, name, base_url, domain, license_policy, enabled
                    )
                    VALUES (
                        'curated', '灶见人工精选', '', 'curated.local',
                        'curated', TRUE
                    )
                    ON CONFLICT (code) DO NOTHING
                    """
                )
        inserted = seed_curated(writer)
        print(f"curated recipes inserted: {inserted}")
        game_levels = load_level_catalog(BASE_DIR / "data" / "game_levels.json")
        seeded_levels = GameLevelSeedRepository(database).seed(game_levels)
        print(f"game levels seeded: {seeded_levels}")


if __name__ == "__main__":
    main()
