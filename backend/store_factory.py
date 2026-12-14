from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from config import Settings
from postgres_store import Database, PostgresRecipeStore
from recipe_store import RecipeStore
from redis_support import RedisService


def build_recipe_store(
    data_path: Path,
    settings: Settings,
) -> tuple[Any, Database | None, RedisService | None, dict[str, Any]]:
    database_health: dict[str, Any]
    database: Database | None = None
    redis_service: RedisService | None = None

    if settings.database_url:
        try:
            database = Database(settings.database_url)
            if database.ping():
                store = PostgresRecipeStore(database)
                database_health = {
                    "engine": "postgresql",
                    "status": "connected",
                }
            else:
                raise RuntimeError("PostgreSQL ping failed")
        except Exception as error:
            print(f"[db] PostgreSQL unavailable, using JSON fallback: {error}")
            store = RecipeStore(data_path)
            database_health = {
                "engine": "postgresql",
                "status": "fallback",
                "detail": str(error),
            }
    else:
        store = RecipeStore(data_path)
        database_health = {"engine": "json", "status": "local"}

    if settings.redis_url:
        try:
            redis_service = RedisService(settings.redis_url)
            redis_service.ping()
            recipes = store.all()
            if recipes:
                redis_service.cache_recipe_snapshot(
                    recipes, settings.redis_cache_seconds
                )
        except Exception as error:
            print(f"[redis] Redis unavailable: {error}", file=sys.stderr)
            redis_service = None

    redis_health = (
        {"status": "connected"}
        if redis_service is not None
        else {"status": "fallback" if settings.redis_url else "disabled"}
    )
    return store, database, redis_service, {
        "database": database_health,
        "redis": redis_health,
    }
