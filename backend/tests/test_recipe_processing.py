from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from recipe_processing import (  # noqa: E402
    build_recipe,
    clean_dish_name,
    normalize_ingredient_name,
    parse_amount,
    split_ingredient,
)


class RecipeProcessingTests(unittest.TestCase):
    def test_clean_dish_name_removes_page_suffix(self) -> None:
        self.assertEqual(clean_dish_name("韭菜炒莴笋丝的做法大全_豆果美食"), "韭菜炒莴笋丝")
        self.assertEqual(clean_dish_name("【家常菜】红烧肉"), "红烧肉")

    def test_normalize_common_aliases(self) -> None:
        self.assertEqual(normalize_ingredient_name("西红柿"), "番茄")
        self.assertEqual(normalize_ingredient_name("猪里脊肉"), "里脊肉")
        self.assertEqual(normalize_ingredient_name("蒜头"), "大蒜")

    def test_parse_amount_and_split_ingredient(self) -> None:
        parsed = parse_amount("约300克")
        self.assertEqual(parsed.quantity, 300)
        self.assertEqual(parsed.unit, "克")
        self.assertEqual(split_ingredient("西红柿: 2个"), ("番茄", "2个", ""))
        self.assertEqual(split_ingredient("莴笋 1条")[0:2], ("莴笋", "1条"))
        self.assertEqual(split_ingredient("面包 四片")[0:2], ("面包", "四片"))

    def test_build_recipe_classifies_main_and_seasoning(self) -> None:
        recipe, issues = build_recipe(
            recipe_id="douguo-1",
            name="韭菜炒莴笋丝的做法",
            raw_ingredients=["莴笋: 1条", "韭菜: 1把", "食用油: 适量", "盐: 适量"],
            raw_steps=["步骤1 莴笋切丝", "步骤2 热锅后炒熟调味"],
            source_name="豆果美食",
            source_url="https://www.douguo.com/cookbook/1.html",
        )
        self.assertEqual(recipe["name"], "韭菜炒莴笋丝")
        self.assertEqual([item["name"] for item in recipe["ingredients"]], ["莴笋", "韭菜"])
        self.assertIn("食用油", [item["name"] for item in recipe["seasonings"]])
        self.assertGreaterEqual(recipe["quality_score"], 70)
        self.assertEqual(issues, [])


if __name__ == "__main__":
    unittest.main()
