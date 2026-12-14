from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from config import Settings  # noqa: E402
from recipe_crawler import RecipeCrawler  # noqa: E402


HTML = """
<!doctype html>
<html>
  <head><title>番茄炒蛋的做法_豆果美食</title></head>
  <body>
    <h1>番茄炒蛋</h1>
    <script>
      {"@context":"https://schema.org","@type":"Recipe",
       "name":"番茄炒蛋",
       "recipeIngredient":["西红柿: 2个","鸡蛋: 3个","盐: 适量","食用油: 1汤匙"]}
    </script>
    <div class="stepinfo"><p>步骤1</p>番茄切块，鸡蛋打散</div>
    <div class="stepinfo"><p>步骤2</p>先炒鸡蛋，再下番茄调味</div>
  </body>
</html>
"""


class RecipeCrawlerTests(unittest.TestCase):
    def test_split_numbered_mobile_instructions(self) -> None:
        steps = RecipeCrawler.split_instruction_text(
            "1、食材切块 2、热锅下油 3、翻炒调味后出锅"
        )
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[1], "热锅下油")

    def test_parse_douguo_style_json_ld_and_steps(self) -> None:
        settings = Settings(
            database_url=None,
            redis_url=None,
            crawler_user_agent="XMetaiFoodBot/0.1",
            crawler_timeout_seconds=10,
            crawler_default_delay_seconds=1,
            redis_cache_seconds=60,
        )
        crawler = RecipeCrawler(None, settings)  # type: ignore[arg-type]
        recipe = crawler.parse_recipe(
            HTML,
            "https://www.douguo.com/cookbook/3148951.html",
        )
        self.assertIsNotNone(recipe)
        assert recipe is not None
        self.assertEqual(recipe["name"], "番茄炒蛋")
        self.assertEqual(recipe["ingredients"][0]["name"], "番茄")
        self.assertEqual(len(recipe["steps"]), 2)
        self.assertGreaterEqual(recipe["quality_score"], 70)


if __name__ == "__main__":
    unittest.main()
