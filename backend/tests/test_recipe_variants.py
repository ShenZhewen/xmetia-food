from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from recipe_store import RecipeStore  # noqa: E402
from postgres_store import canonical_row_to_recipe  # noqa: E402


def variant_recipe(
    recipe_id: str,
    *,
    rank: int,
    variant_name: str,
    dish_id: str = "tomato-eggs",
) -> dict:
    return {
        "id": recipe_id,
        "dish_id": dish_id,
        "name": "番茄炒蛋",
        "variant_key": f"variant-{rank}",
        "variant_name": variant_name,
        "published_rank": rank,
        "approval_score": 90 - rank,
        "summary": f"{variant_name}做法",
        "cuisine": "家常菜",
        "difficulty": "简单",
        "time_minutes": 12,
        "servings": 2,
        "icon": "🍅",
        "tags": ["快手"],
        "aliases": ["西红柿炒鸡蛋"],
        "ingredients": [
            {"name": "番茄", "amount": "2个"},
            {"name": "鸡蛋", "amount": "3个"},
        ],
        "seasonings": [{"name": "盐", "amount": "适量"}],
        "steps": ["炒熟。"],
        "tips": [],
        "location": {
            "province": "全国",
            "city": "全国流传",
            "latitude": 35.0,
            "longitude": 104.0,
            "precision": "national",
            "note": "家庭常做菜，不限定单一发源地。",
        },
    }


class RecipeVariantTests(unittest.TestCase):
    def test_catalog_exposes_one_dish_with_switchable_variants(self) -> None:
        store = RecipeStore.from_recipes(
            [
                variant_recipe("savory", rank=1, variant_name="咸鲜"),
                variant_recipe("sweet", rank=2, variant_name="甜口"),
            ]
        )

        self.assertEqual([item["id"] for item in store.all()], ["savory"])
        primary = store.get("savory")
        self.assertEqual(
            [item["id"] for item in primary["variants"]],
            ["savory", "sweet"],
        )
        chosen = store.get("sweet")
        self.assertEqual(chosen["variant_name"], "甜口")
        self.assertEqual(len(chosen["variants"]), 2)
        self.assertEqual(store.stats()["recipe_count"], 1)
        self.assertEqual(store.stats()["variant_count"], 2)

    def test_primary_variant_is_chosen_by_published_rank(self) -> None:
        store = RecipeStore.from_recipes(
            [
                variant_recipe("sweet", rank=2, variant_name="甜口"),
                variant_recipe("savory", rank=1, variant_name="咸鲜"),
            ]
        )

        self.assertEqual(store.all()[0]["id"], "savory")
        self.assertTrue(store.all()[0]["is_primary_variant"])

    def test_curated_catalog_has_geo_metadata_and_bounded_published_variants(self) -> None:
        store = RecipeStore(BACKEND_DIR / "data" / "recipes.json")
        variants = store.all_variants()

        self.assertEqual(len(store.all()), 20)
        self.assertGreaterEqual(len(variants), 21)

        ranks_by_dish: dict[str, list[int]] = {}
        for recipe in variants:
            location = recipe.get("location") or {}
            self.assertTrue(recipe.get("dish_id"), recipe["id"])
            self.assertTrue(recipe.get("variant_key"), recipe["id"])
            self.assertTrue(recipe.get("variant_name"), recipe["id"])
            self.assertIn(
                location.get("precision"),
                {"city", "province", "national"},
                recipe["id"],
            )
            self.assertTrue(location.get("province"), recipe["id"])
            self.assertTrue(location.get("city"), recipe["id"])
            self.assertGreaterEqual(float(location["latitude"]), 17.0)
            self.assertLessEqual(float(location["latitude"]), 54.0)
            self.assertGreaterEqual(float(location["longitude"]), 73.0)
            self.assertLessEqual(float(location["longitude"]), 136.0)
            ranks_by_dish.setdefault(recipe["dish_id"], []).append(
                int(recipe["published_rank"])
            )

        for dish_id, ranks in ranks_by_dish.items():
            self.assertLessEqual(len(ranks), 4, dish_id)
            self.assertEqual(len(ranks), len(set(ranks)), dish_id)
            self.assertTrue(all(1 <= rank <= 4 for rank in ranks), dish_id)

        tomato_variants = [
            recipe
            for recipe in variants
            if recipe["dish_id"] == "tomato-eggs"
        ]
        self.assertEqual(
            {recipe["variant_name"] for recipe in tomato_variants},
            {"家常咸鲜", "江南甜口"},
        )

    def test_postgres_row_joins_dish_location_and_variant_fields(self) -> None:
        canonical = {
            "id": "tomato-eggs-sweet",
            "name": "番茄炒蛋",
            "summary": "甜口",
            "ingredients": [],
            "steps": [],
            "source": "灶见精选",
        }
        row = {
            "canonical": canonical,
            "dish_id": "tomato-eggs",
            "variant_key": "sweet",
            "variant_name": "江南甜口",
            "published_rank": 2,
            "review_score": 90,
            "dish_name": "番茄炒蛋",
            "province": "全国",
            "city": "全国流传",
            "latitude": 35.0,
            "longitude": 104.0,
            "geo_precision": "national",
            "geo_note": "不限定单一发源地。",
        }

        recipe = canonical_row_to_recipe(row)

        self.assertEqual(recipe["dish_id"], "tomato-eggs")
        self.assertEqual(recipe["variant_name"], "江南甜口")
        self.assertEqual(recipe["published_rank"], 2)
        self.assertEqual(recipe["location"]["precision"], "national")
        self.assertEqual(recipe["location"]["latitude"], 35.0)
        self.assertNotIn("location", canonical)

    def test_postgres_row_keeps_international_dish_country(self) -> None:
        recipe = canonical_row_to_recipe(
            {
                "canonical": {
                    "id": "japanese-curry",
                    "name": "日式咖喱",
                    "ingredients": [],
                    "steps": [],
                },
                "dish_id": "japanese-curry",
                "published_rank": 1,
                "review_score": 90,
                "dish_name": "日式咖喱",
                "country": "日本",
                "province": "东京都",
                "city": "东京",
                "latitude": 35.6762,
                "longitude": 139.6503,
                "geo_precision": "city",
                "geo_note": "按日式家常咖喱归档。",
            }
        )

        self.assertEqual(recipe["location"]["country"], "日本")


if __name__ == "__main__":
    unittest.main()
