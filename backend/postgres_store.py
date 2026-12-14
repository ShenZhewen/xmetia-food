from __future__ import annotations

from typing import Any

from recipe_store import RecipeStore


class Database:
    def __init__(self, dsn: str):
        try:
            import psycopg2
            from psycopg2.extras import RealDictCursor
        except ImportError as error:
            raise RuntimeError(
                "PostgreSQL 驱动未安装；请安装 python3-psycopg2"
            ) from error
        self.dsn = dsn
        self._psycopg2 = psycopg2
        self._cursor_factory = RealDictCursor

    def connect(self):
        return self._psycopg2.connect(
            self.dsn,
            cursor_factory=self._cursor_factory,
            connect_timeout=5,
        )

    def ping(self) -> bool:
        with self.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 AS ok")
                return cursor.fetchone()["ok"] == 1


class PostgresRecipeStore:
    """Read model backed by PostgreSQL's canonical recipe JSON."""

    def __init__(self, database: Database):
        self.database = database
        self._store = RecipeStore.from_recipes(self._load())

    def _load(self) -> list[dict[str, Any]]:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT canonical
                    FROM recipes
                    WHERE status IN ('reviewed', 'published')
                    ORDER BY quality_score DESC, name
                    """
                )
                return [
                    dict(row["canonical"])
                    for row in cursor.fetchall()
                    if row.get("canonical")
                ]

    def refresh(self) -> None:
        self._store = RecipeStore.from_recipes(self._load())

    def all(self) -> list[dict[str, Any]]:
        return self._store.all()

    def get(self, recipe_id: str) -> dict[str, Any] | None:
        return self._store.get(recipe_id)

    def search(
        self,
        query: str = "",
        tag: str = "",
        max_results: int | None = None,
    ) -> list[dict[str, Any]]:
        return self._store.search(query=query, tag=tag, max_results=max_results)

    def matching_ingredients(
        self, ingredient_names: list[str]
    ) -> list[tuple[dict[str, Any], int]]:
        return self._store.matching_ingredients(ingredient_names)

    def ingredient_catalog(self) -> set[str]:
        return self._store.ingredient_catalog()

    def stats(self) -> dict[str, Any]:
        return self._store.stats()
