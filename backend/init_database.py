from __future__ import annotations

import argparse
import json
from pathlib import Path

from config import Settings
from postgres_store import Database
from recipe_repository import PostgresRecipeWriter


BASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = BASE_DIR.parent / "db" / "schema.sql"


def seed_curated(writer: PostgresRecipeWriter) -> int:
    payload = json.loads(
        (BASE_DIR / "data" / "recipes.json").read_text(encoding="utf-8")
    )
    source_id = int(writer.source("curated")["id"])
    count = 0
    for recipe in payload["recipes"]:
        if writer.find_duplicate(recipe):
            continue
        writer.upsert_recipe(
            recipe,
            source_id=source_id,
            source_code="curated",
            source_url=recipe.get("reference_url", ""),
            document_id=None,
            attribution="人工审核的初始精选菜谱",
            license_policy="curated",
            status="published",
        )
        count += 1
    return count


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


if __name__ == "__main__":
    main()
