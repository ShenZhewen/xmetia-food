from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ChatStore:
    """SQLite-backed chat history for the single-server MVP."""

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    mode TEXT,
                    recipe_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_chat_messages_session
                ON chat_messages (session_id, id)
                """
            )

    def record_exchange(
        self,
        session_id: str,
        user_message: str,
        response: dict[str, Any],
    ) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        recipe = response.get("recipe")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_messages
                    (session_id, role, content, mode, recipe_json, created_at)
                VALUES (?, 'user', ?, NULL, NULL, ?)
                """,
                (session_id, user_message, now),
            )
            connection.execute(
                """
                INSERT INTO chat_messages
                    (session_id, role, content, mode, recipe_json, created_at)
                VALUES (?, 'assistant', ?, ?, ?, ?)
                """,
                (
                    session_id,
                    response.get("reply", ""),
                    response.get("mode"),
                    json.dumps(recipe, ensure_ascii=False) if recipe else None,
                    now,
                ),
            )

    def history(self, session_id: str, limit: int = 40) -> list[dict[str, Any]]:
        safe_limit = max(1, min(100, limit))
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, role, content, mode, recipe_json, created_at
                FROM (
                    SELECT id, role, content, mode, recipe_json, created_at
                    FROM chat_messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                )
                ORDER BY id
                """,
                (session_id, safe_limit),
            ).fetchall()

        messages: list[dict[str, Any]] = []
        for row in rows:
            messages.append(
                {
                    "id": row["id"],
                    "role": row["role"],
                    "content": row["content"],
                    "mode": row["mode"],
                    "recipe": (
                        json.loads(row["recipe_json"]) if row["recipe_json"] else None
                    ),
                    "created_at": row["created_at"],
                }
            )
        return messages


class PostgresChatStore:
    def __init__(self, database) -> None:
        self.database = database

    def record_exchange(
        self,
        session_id: str,
        user_message: str,
        response: dict[str, Any],
    ) -> None:
        try:
            from psycopg2.extras import Json
        except ImportError as error:
            raise RuntimeError("PostgreSQL 驱动未安装") from error

        recipe = response.get("recipe")
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO chat_sessions (session_id)
                    VALUES (%s)
                    ON CONFLICT (session_id)
                    DO UPDATE SET last_seen_at = NOW()
                    """,
                    (session_id,),
                )
                cursor.execute(
                    """
                    INSERT INTO chat_messages
                        (session_id, role, content, mode, recipe_id, recipe_json)
                    VALUES (%s, 'user', %s, NULL, NULL, NULL)
                    """,
                    (session_id, user_message),
                )
                cursor.execute(
                    """
                    INSERT INTO chat_messages
                        (session_id, role, content, mode, recipe_id, recipe_json)
                    VALUES (%s, 'assistant', %s, %s, %s, %s)
                    """,
                    (
                        session_id,
                        response.get("reply", ""),
                        response.get("mode"),
                        recipe.get("id") if recipe else None,
                        Json(recipe) if recipe else None,
                    ),
                )

    def history(self, session_id: str, limit: int = 40) -> list[dict[str, Any]]:
        safe_limit = max(1, min(100, limit))
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, role, content, mode, recipe_json, created_at
                    FROM (
                        SELECT id, role, content, mode, recipe_json, created_at
                        FROM chat_messages
                        WHERE session_id = %s
                        ORDER BY id DESC
                        LIMIT %s
                    ) recent
                    ORDER BY id
                    """,
                    (session_id, safe_limit),
                )
                rows = cursor.fetchall()

        return [
            {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "mode": row["mode"],
                "recipe": row["recipe_json"],
                "created_at": row["created_at"].isoformat(timespec="seconds"),
            }
            for row in rows
        ]


def create_chat_store(database_path: Path, database=None):
    if database is not None:
        return PostgresChatStore(database)
    return ChatStore(database_path)
