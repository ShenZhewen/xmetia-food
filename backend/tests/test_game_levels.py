from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from game_levels import (  # noqa: E402
    STAGE_POINTS,
    load_level_catalog,
    validate_level,
    validate_level_catalog,
    visible_levels,
)


class GameLevelCatalogTests(unittest.TestCase):
    def test_seed_catalog_has_four_complete_published_levels(self) -> None:
        levels = load_level_catalog(BACKEND_DIR / "data" / "game_levels.json")

        self.assertEqual(
            [level["level_key"] for level in levels],
            [
                "tomato-eggs-savory",
                "tomato-eggs-sweet",
                "scallion-oil-noodles",
                "gongbao-jiding",
            ],
        )
        for level in levels:
            self.assertEqual(level["status"], "published")
            self.assertTrue(level.get("reviewed_by"))
            self.assertTrue(level.get("review_notes"))
            stages = level["stages"]
            self.assertEqual(
                [stage["id"] for stage in stages],
                ["prep", "heat", "season", "plate"],
            )
            self.assertEqual(
                {stage["id"]: stage["points"] for stage in stages},
                STAGE_POINTS,
            )
            tasks = [task for stage in stages for task in stage["tasks"]]
            self.assertGreaterEqual(len(tasks), 9, level["level_key"])
            self.assertLessEqual(len(tasks), 11, level["level_key"])
            self.assertEqual(
                len({task["id"] for task in tasks}),
                len(tasks),
                level["level_key"],
            )
            kinds = {task["kind"] for task in tasks}
            self.assertIn("choice", kinds)
            self.assertIn("sort", kinds)
            self.assertIn("hold", kinds)

    def test_level_validation_rejects_stage_with_wrong_points(self) -> None:
        level = {
            "level_key": "broken",
            "recipe_id": "tomato-eggs",
            "version": 1,
            "status": "published",
            "title": "番茄炒蛋",
            "subtitle": "家常咸鲜",
            "difficulty": "简单",
            "estimated_seconds": 180,
            "reviewed_by": "editorial",
            "review_notes": "ok",
            "stages": [
                {
                    "id": "prep",
                    "name": "备菜",
                    "points": 24,
                    "improvement": "先切配再开火。",
                    "tasks": [],
                }
            ],
        }

        with self.assertRaisesRegex(ValueError, "备菜"):
            validate_level(level)

    def test_catalog_rejects_two_published_versions_for_one_recipe(self) -> None:
        base = {
            "recipe_id": "tomato-eggs",
            "status": "published",
            "title": "番茄炒蛋",
            "subtitle": "家常咸鲜",
            "difficulty": "简单",
            "estimated_seconds": 180,
            "reviewed_by": "editorial",
            "review_notes": "ok",
            "stages": [],
        }
        levels = [
            {**base, "level_key": "tomato-v1", "version": 1},
            {**base, "level_key": "tomato-v2", "version": 2},
        ]

        with self.assertRaisesRegex(ValueError, "只能有一个已发布"):
            validate_level_catalog(levels)

    def test_visible_levels_only_include_published_levels_and_recipes(self) -> None:
        levels = [
            {
                "level_key": "live",
                "recipe_id": "tomato-eggs",
                "status": "published",
            },
            {
                "level_key": "draft",
                "recipe_id": "mapo-tofu",
                "status": "draft",
            },
            {
                "level_key": "orphan",
                "recipe_id": "missing-recipe",
                "status": "published",
            },
        ]
        published_recipe_ids = {"tomato-eggs", "mapo-tofu"}

        visible = visible_levels(levels, published_recipe_ids)

        self.assertEqual([level["level_key"] for level in visible], ["live"])


if __name__ == "__main__":
    unittest.main()
