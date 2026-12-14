from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from game_levels import load_level_catalog  # noqa: E402
from game_repository import (  # noqa: E402
    GameLevelSeedRepository,
    LocalGameLevelStore,
)
from recipe_store import RecipeStore  # noqa: E402


def minimal_recipe(recipe_id: str, name: str) -> dict:
    return {
        "id": recipe_id,
        "dish_id": recipe_id,
        "name": name,
        "variant_key": "classic",
        "variant_name": "经典",
        "published_rank": 1,
        "approval_score": 90,
        "summary": "",
        "cuisine": "家常菜",
        "difficulty": "简单",
        "time_minutes": 15,
        "servings": 2,
        "icon": "🍲",
        "tags": [],
        "aliases": [],
        "ingredients": [],
        "seasonings": [],
        "steps": [],
        "tips": [],
    }


class GameLevelRepositoryTests(unittest.TestCase):
    def test_local_store_exposes_only_published_levels_with_live_recipes(self) -> None:
        recipes = RecipeStore.from_recipes(
            [
                minimal_recipe("tomato-eggs", "番茄炒蛋"),
                minimal_recipe("mapo-tofu", "麻婆豆腐"),
            ]
        )
        levels = [
            {
                "level_key": "tomato",
                "recipe_id": "tomato-eggs",
                "version": 1,
                "status": "published",
                "title": "番茄炒蛋",
            },
            {
                "level_key": "mapo-draft",
                "recipe_id": "mapo-tofu",
                "version": 1,
                "status": "draft",
                "title": "麻婆豆腐",
            },
            {
                "level_key": "orphan",
                "recipe_id": "missing",
                "version": 1,
                "status": "published",
                "title": "失效菜谱",
            },
        ]

        store = LocalGameLevelStore(levels, recipes)
        items = store.list_published()

        self.assertEqual([item["level_key"] for item in items], ["tomato"])
        self.assertEqual(items[0]["recipe"]["id"], "tomato-eggs")

    def test_seed_levels_all_reference_live_curated_recipes(self) -> None:
        recipes = RecipeStore(BACKEND_DIR / "data" / "recipes.json")
        levels = load_level_catalog(BACKEND_DIR / "data" / "game_levels.json")

        for level in levels:
            recipe = recipes.get(level["recipe_id"])
            self.assertIsNotNone(recipe, level["recipe_id"])
            self.assertEqual(recipe["name"], level["title"])
            self.assertEqual(recipe["variant_name"], level["subtitle"])


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL"),
    "需要 TEST_DATABASE_URL 指向隔离的 PostgreSQL 测试库",
)
class GameLevelPostgresConstraintTests(unittest.TestCase):
    def test_database_allows_only_one_published_version_per_recipe(self) -> None:
        from postgres_store import Database
        from recipe_repository import PostgresRecipeWriter

        database = Database(os.environ["TEST_DATABASE_URL"])
        writer = PostgresRecipeWriter(database)
        writer.apply_schema(BACKEND_DIR.parent / "db" / "schema.sql")
        recipe = {
            **minimal_recipe("tomato-eggs", "番茄炒蛋"),
            "location": {
                "province": "全国",
                "city": "全国流传",
                "latitude": 35.0,
                "longitude": 104.0,
                "precision": "national",
                "note": "测试",
            },
        }
        levels = load_level_catalog(BACKEND_DIR / "data" / "game_levels.json")
        with database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("TRUNCATE game_levels, recipe_review_runs, recipe_revisions, recipe_source_links, recipe_aliases, recipe_tags, recipe_steps, recipe_ingredients, recipes, dishes, recipe_sources RESTART IDENTITY CASCADE")
                cursor.execute(
                    """
                    INSERT INTO recipe_sources (
                        code, name, base_url, domain, license_policy, enabled
                    ) VALUES ('curated', '测试', '', 'test.local', 'curated', TRUE)
                    """
                )
        source_id = int(writer.source("curated")["id"])
        writer.upsert_recipe(
            recipe,
            source_id=source_id,
            source_code="curated",
            source_url="",
            document_id=None,
            attribution="测试",
            license_policy="curated",
            status="published",
        )
        repository = GameLevelSeedRepository(database)
        repository.seed([levels[0]])
        second = {**levels[0], "level_key": "tomato-eggs-v2", "version": 2}

        from psycopg2.errors import UniqueViolation

        with self.assertRaises(UniqueViolation):
            repository.seed([second])


if __name__ == "__main__":
    unittest.main()
