from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from chat_engine import ChatEngine  # noqa: E402
from recipe_store import RecipeStore  # noqa: E402


class ChatEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.store = RecipeStore(BACKEND_DIR / "data" / "recipes.json")
        cls.engine = ChatEngine(cls.store)

    def test_seed_catalog_contains_known_recipes(self) -> None:
        self.assertGreaterEqual(len(self.store.all()), 20)
        self.assertIsNotNone(self.store.get("gongbao-jiding"))
        self.assertIsNotNone(self.store.get("tomato-eggs"))

    def test_exact_dish_returns_structured_recipe(self) -> None:
        response = self.engine.reply("exact", "宫保鸡丁怎么做？")
        self.assertEqual(response["mode"], "curated")
        self.assertEqual(response["recipe"]["name"], "宫保鸡丁")
        self.assertTrue(response["recipe"]["steps"])

    def test_ingredients_produce_recommendations_and_composed_recipe(self) -> None:
        response = self.engine.reply(
            "ingredients",
            "冰箱里有鸡胸肉、西兰花和蘑菇，两个人吃，减脂，30分钟",
        )
        self.assertIn(response["mode"], {"hybrid", "generated"})
        self.assertIn("鸡胸肉", [item["name"] for item in response["recipe"]["ingredients"]])
        self.assertIn("西兰花", [item["name"] for item in response["recipe"]["ingredients"]])
        self.assertIn("蘑菇", [item["name"] for item in response["recipe"]["ingredients"]])
        self.assertGreaterEqual(len(response["suggestions"]), 1)

    def test_time_filter_excludes_long_recipes(self) -> None:
        response = self.engine.reply("time", "推荐几个20分钟内能做完的快手菜")
        self.assertTrue(response["suggestions"])
        self.assertTrue(
            all(recipe["time_minutes"] <= 20 for recipe in response["suggestions"])
        )

    def test_empty_message_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.engine.reply("empty", "   ")


if __name__ == "__main__":
    unittest.main()

