from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Iterable

from game_levels import load_level_catalog, validate_level_catalog
from postgres_store import Database
from recipe_store import RecipeStore


class LocalGameLevelStore:
    def __init__(
        self,
        levels: Iterable[dict[str, Any]],
        recipe_store: RecipeStore,
    ):
        self._levels = [copy.deepcopy(level) for level in levels]
        self._recipes = recipe_store

    def list_published(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for level in self._levels:
            if level.get("status") != "published":
                continue
            recipe = self._recipes.get(str(level.get("recipe_id") or ""))
            if recipe is None:
                continue
            item = copy.deepcopy(level)
            item["recipe"] = recipe
            items.append(item)
        items.sort(
            key=lambda item: (
                int(item.get("sort_order") or 100),
                str(item.get("level_key") or ""),
                int(item.get("version") or 0),
            )
        )
        return items


class PostgresGameLevelStore:
    def __init__(self, database: Database, recipe_store: RecipeStore):
        self.database = database
        self._recipes = recipe_store

    def list_published(self) -> list[dict[str, Any]]:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        level_key,
                        recipe_id,
                        version,
                        title,
                        subtitle,
                        difficulty,
                        estimated_seconds,
                        sort_order,
                        config,
                        reviewed_by,
                        review_notes,
                        published_at
                    FROM game_levels
                    WHERE status = 'published'
                    ORDER BY sort_order, level_key, version
                    """
                )
                rows = [dict(row) for row in cursor.fetchall()]

        items: list[dict[str, Any]] = []
        for row in rows:
            recipe = self._recipes.get(str(row["recipe_id"]))
            if recipe is None:
                continue
            config = copy.deepcopy(row.get("config") or {})
            item = {**config, **{key: value for key, value in row.items() if key != "config"}}
            if hasattr(item.get("published_at"), "isoformat"):
                item["published_at"] = item["published_at"].isoformat()
            item["recipe"] = recipe
            items.append(item)
        items.sort(
            key=lambda item: (
                int(item.get("sort_order") or 100),
                str(item.get("level_key") or ""),
                int(item.get("version") or 0),
            )
        )
        return items


class GameLevelSeedRepository:
    def __init__(self, database: Database):
        self.database = database
        try:
            from psycopg2.extras import Json
        except ImportError as error:
            raise RuntimeError("PostgreSQL 驱动未安装") from error
        self._json = Json

    def seed(self, levels: Iterable[dict[str, Any]]) -> int:
        catalog = validate_level_catalog(levels)
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                for level in catalog:
                    published = level["status"] == "published"
                    cursor.execute(
                        """
                        INSERT INTO game_levels (
                            level_key, recipe_id, version, status,
                            title, subtitle, difficulty, estimated_seconds,
                            sort_order,
                            config, reviewed_by, review_notes,
                            reviewed_at, published_at
                        )
                        VALUES (
                            %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s,
                            %s, %s, %s,
                            CASE WHEN %s THEN NOW() ELSE NULL END,
                            CASE WHEN %s THEN NOW() ELSE NULL END
                        )
                        ON CONFLICT (level_key, version) DO UPDATE SET
                            recipe_id = EXCLUDED.recipe_id,
                            status = EXCLUDED.status,
                            title = EXCLUDED.title,
                            subtitle = EXCLUDED.subtitle,
                            difficulty = EXCLUDED.difficulty,
                            estimated_seconds = EXCLUDED.estimated_seconds,
                            sort_order = EXCLUDED.sort_order,
                            config = EXCLUDED.config,
                            reviewed_by = EXCLUDED.reviewed_by,
                            review_notes = EXCLUDED.review_notes,
                            reviewed_at = CASE
                                WHEN EXCLUDED.reviewed_by IS NOT NULL THEN NOW()
                                ELSE game_levels.reviewed_at
                            END,
                            published_at = CASE
                                WHEN EXCLUDED.status = 'published' THEN NOW()
                                ELSE game_levels.published_at
                            END,
                            updated_at = NOW()
                        """,
                        (
                            level["level_key"],
                            level["recipe_id"],
                            level["version"],
                            level["status"],
                            level["title"],
                            level["subtitle"],
                            level["difficulty"],
                            level["estimated_seconds"],
                            int(level.get("sort_order") or 100),
                            self._json(level),
                            level.get("reviewed_by"),
                            level.get("review_notes") or "",
                            published,
                            published,
                        ),
                    )
        return len(catalog)


def build_game_level_store(
    database: Database | None,
    recipe_store: RecipeStore,
    seed_path: str | Path,
) -> LocalGameLevelStore | PostgresGameLevelStore:
    if database is None:
        levels = load_level_catalog(seed_path)
        return LocalGameLevelStore(levels, recipe_store)
    return PostgresGameLevelStore(database, recipe_store)
