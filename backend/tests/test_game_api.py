from __future__ import annotations

import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import server  # noqa: E402
from game_repository import LocalGameLevelStore  # noqa: E402
from game_levels import load_level_catalog  # noqa: E402
from recipe_store import RecipeStore  # noqa: E402


class GameApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.original_game_store = getattr(server, "game_store", None)
        cls.original_store = server.store
        recipes = RecipeStore(BACKEND_DIR / "data" / "recipes.json")
        server.store = recipes
        levels = load_level_catalog(BACKEND_DIR / "data" / "game_levels.json")
        server.game_store = LocalGameLevelStore(levels, recipes)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.ApiHandler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=2)
        server.store = cls.original_store
        if cls.original_game_store is None:
            del server.game_store
        else:
            server.game_store = cls.original_game_store

    def get_json(self, path: str) -> dict:
        with urlopen(f"{self.base_url}{path}", timeout=3) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_game_levels_endpoint_returns_four_published_levels(self) -> None:
        payload = self.get_json("/api/game-levels")

        self.assertEqual(payload["total"], 4)
        self.assertEqual(
            [item["recipe_id"] for item in payload["items"]],
            [
                "tomato-eggs",
                "tomato-eggs-sweet",
                "scallion-oil-noodles",
                "gongbao-jiding",
            ],
        )
        for item in payload["items"]:
            self.assertEqual(item["status"], "published")
            self.assertTrue(item["recipe"]["id"])
            self.assertGreaterEqual(item["version"], 1)

    def test_health_reports_game_level_count(self) -> None:
        payload = self.get_json("/api/health")

        self.assertEqual(payload["game_level_count"], 4)


if __name__ == "__main__":
    unittest.main()
