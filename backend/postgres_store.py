from __future__ import annotations

from typing import Any

from recipe_store import RecipeStore


def canonical_row_to_recipe(row: dict[str, Any]) -> dict[str, Any]:
    recipe = dict(row["canonical"] or {})
    recipe.update(
        {
            "dish_id": row.get("dish_id") or recipe.get("dish_id") or recipe["id"],
            "dish_name": row.get("dish_name") or recipe.get("name", ""),
            "variant_key": row.get("variant_key") or "classic",
            "variant_name": row.get("variant_name") or "经典",
            "published_rank": row.get("published_rank"),
            "approval_score": (
                float(row["review_score"])
                if row.get("review_score") is not None
                else recipe.get("approval_score")
            ),
        }
    )
    precision = row.get("geo_precision")
    if precision:
        recipe["location"] = {
            "country": row.get("country") or "中国",
            "province": row.get("province") or "",
            "city": row.get("city") or "",
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "precision": precision,
            "note": row.get("geo_note") or "",
        }
    return recipe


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
                    SELECT
                        r.canonical,
                        r.dish_id,
                        r.variant_key,
                        r.variant_name,
                        r.published_rank,
                        r.review_score,
                        d.canonical_name AS dish_name,
                        d.country,
                        d.province,
                        d.city,
                        d.latitude,
                        d.longitude,
                        d.geo_precision,
                        d.geo_note
                    FROM recipes AS r
                    JOIN dishes AS d ON d.id = r.dish_id
                    WHERE r.status = 'published'
                      AND r.published_rank BETWEEN 1 AND 4
                      AND d.status = 'published'
                    ORDER BY d.canonical_name, r.published_rank, r.id
                    """
                )
                return [
                    canonical_row_to_recipe(dict(row))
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
