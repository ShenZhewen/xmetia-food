from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from chat_store import ChatStore  # noqa: E402


class ChatStoreTests(unittest.TestCase):
    def test_exchange_is_persisted_with_recipe(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ChatStore(Path(temp_dir) / "chat.db")
            response = {
                "reply": "可以做番茄炒蛋。",
                "mode": "curated",
                "recipe": {
                    "id": "tomato-eggs",
                    "name": "番茄炒蛋",
                    "icon": "🍅",
                },
            }

            store.record_exchange("session-a", "番茄炒蛋怎么做", response)
            history = store.history("session-a")

            self.assertEqual([item["role"] for item in history], ["user", "assistant"])
            self.assertEqual(history[0]["content"], "番茄炒蛋怎么做")
            self.assertEqual(history[1]["recipe"]["name"], "番茄炒蛋")
            self.assertEqual(store.history("another-session"), [])


if __name__ == "__main__":
    unittest.main()
