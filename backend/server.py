from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from ai_client import DeepSeekClient
from chat_store import create_chat_store
from chat_engine import ChatEngine
from config import Settings
from game_repository import build_game_level_store
from store_factory import build_recipe_store


BASE_DIR = Path(__file__).resolve().parent
settings = Settings.from_env()
store, database, redis_service, service_health = build_recipe_store(
    BASE_DIR / "data" / "recipes.json",
    settings,
)
engine = ChatEngine(store)
game_store = build_game_level_store(
    database,
    store,
    BASE_DIR / "data" / "game_levels.json",
)
chat_store = create_chat_store(BASE_DIR / "data" / "xmetai_food.db", database)
ai_client = DeepSeekClient()


class ApiHandler(BaseHTTPRequestHandler):
    server_version = "XMetaiFood/0.2"

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0 or content_length > 1_000_000:
            raise ValueError("请求体无效")
        return json.loads(self.rfile.read(content_length).decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path == "/api/health":
            self._send_json(
                {
                    "status": "ok",
                    "service": "xmetai-food",
                    "version": "0.3",
                    "ai": {
                        "provider": "deepseek",
                        "configured": ai_client.configured,
                        "model": ai_client.model,
                    },
                    "database": service_health["database"],
                    "redis": service_health["redis"],
                    "recipe_count": len(store.all()),
                    "game_level_count": len(game_store.list_published()),
                }
            )
            return
        if path == "/api/game-levels":
            levels = game_store.list_published()
            self._send_json({"items": levels, "total": len(levels)})
            return
        if path == "/api/stats":
            self._send_json(store.stats())
            return
        if path == "/api/recipes":
            params = parse_qs(parsed.query)
            query = params.get("q", [""])[0]
            tag = params.get("tag", [""])[0]
            recipes = store.search(query=query, tag=tag)
            self._send_json({"items": recipes, "total": len(recipes)})
            return
        if path == "/api/chat/history":
            params = parse_qs(parsed.query)
            session_id = str(params.get("session_id", ["anonymous"])[0])[:128]
            try:
                limit = int(params.get("limit", ["40"])[0])
            except ValueError:
                limit = 40
            self._send_json(
                {
                    "session_id": session_id,
                    "items": chat_store.history(session_id, limit),
                }
            )
            return
        if path.startswith("/api/recipes/"):
            recipe_id = path.removeprefix("/api/recipes/")
            recipe = store.get(recipe_id)
            if recipe is None:
                self._send_json({"error": "未找到菜谱"}, status=404)
            else:
                self._send_json(recipe)
            return

        self._send_json({"error": "接口不存在"}, status=404)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/chat":
            self._send_json({"error": "接口不存在"}, status=404)
            return
        try:
            payload = self._read_json()
            session_id = str(payload.get("session_id") or "anonymous")[:128]
            message = str(payload.get("message") or "")
            response = engine.reply(session_id=session_id, message=message)

            if ai_client.configured:
                try:
                    response["reply"] = ai_client.rewrite_reply(message, response)
                    response["ai"] = {
                        "provider": "deepseek",
                        "status": "used",
                        "model": ai_client.model,
                    }
                except RuntimeError as error:
                    print(f"[ai] {error}")
                    response["ai"] = {
                        "provider": "deepseek",
                        "status": "fallback",
                        "model": ai_client.model,
                    }
            else:
                response["ai"] = {
                    "provider": "local",
                    "status": "fallback",
                    "model": None,
                }

            try:
                chat_store.record_exchange(session_id, message, response)
                response["persisted"] = True
            except Exception as error:
                print(f"[db] Failed to persist chat: {error}")
                response["persisted"] = False
            self._send_json(response)
        except (ValueError, json.JSONDecodeError) as error:
            self._send_json({"error": str(error)}, status=400)
        except Exception as error:
            self._send_json({"error": "服务暂时不可用", "detail": str(error)}, status=500)

    def log_message(self, format: str, *args: object) -> None:
        print(f"[api] {self.address_string()} - {format % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="xmetai food API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), ApiHandler)
    print(f"xmetai food API running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping API")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

