from __future__ import annotations

from pathlib import Path
from typing import Any

from postgres_store import Database
from recipe_processing import content_fingerprint, parse_amount


class PostgresRecipeWriter:
    def __init__(self, database: Database):
        self.database = database
        try:
            from psycopg2.extras import Json
        except ImportError as error:
            raise RuntimeError("PostgreSQL 驱动未安装") from error
        self.Json = Json

    def apply_schema(self, schema_path: str | Path) -> None:
        sql = Path(schema_path).read_text(encoding="utf-8")
        with self.database.connect() as connection:
            connection.autocommit = True
            with connection.cursor() as cursor:
                cursor.execute(sql)

    def source(self, code: str) -> dict[str, Any]:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, code, name, base_url, domain,
                           crawl_delay_seconds, license_policy
                    FROM recipe_sources
                    WHERE code = %s
                    """,
                    (code,),
                )
                row = cursor.fetchone()
                if not row:
                    raise ValueError(f"未知来源: {code}")
                return dict(row)

    def ensure_job(self, source_id: int, url: str) -> int:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO crawl_jobs (source_id, url)
                    VALUES (%s, %s)
                    ON CONFLICT (source_id, url) DO UPDATE SET
                        updated_at = NOW()
                    RETURNING id
                    """,
                    (source_id, url),
                )
                return int(cursor.fetchone()["id"])

    def set_job_state(
        self,
        job_id: int,
        status: str,
        *,
        http_status: int | None = None,
        error: str | None = None,
    ) -> None:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE crawl_jobs
                    SET status = %s,
                        http_status = COALESCE(%s, http_status),
                        error = %s,
                        attempts = attempts + CASE WHEN %s = 'running' THEN 1 ELSE 0 END,
                        locked_by = CASE WHEN %s = 'running' THEN 'collector' ELSE NULL END,
                        locked_at = CASE WHEN %s = 'running' THEN NOW() ELSE NULL END,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (
                        status,
                        http_status,
                        error,
                        status,
                        status,
                        status,
                        job_id,
                    ),
                )

    def save_document(
        self,
        *,
        source_id: int,
        job_id: int,
        url: str,
        final_url: str,
        content_hash: str,
        http_status: int,
        raw_html: str,
        content_type: str | None,
        etag: str | None,
        last_modified: str | None,
    ) -> int | None:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO crawl_documents (
                        source_id, job_id, url, final_url, content_hash,
                        http_status, content_type, etag, last_modified, raw_html
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (url, content_hash) DO UPDATE SET
                        fetched_at = NOW()
                    RETURNING id
                    """,
                    (
                        source_id,
                        job_id,
                        url,
                        final_url,
                        content_hash,
                        http_status,
                        content_type,
                        etag,
                        last_modified,
                        raw_html,
                    ),
                )
                row = cursor.fetchone()
                return int(row["id"]) if row else None

    def find_duplicate(self, recipe: dict[str, Any]) -> str | None:
        fingerprint = content_fingerprint(recipe["name"], recipe["ingredients"])
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id
                    FROM recipes
                    WHERE content_fingerprint = %s
                       OR LOWER(name) = LOWER(%s)
                    LIMIT 1
                    """,
                    (fingerprint, recipe["name"]),
                )
                row = cursor.fetchone()
                return row["id"] if row else None

    def _ingredient_id(self, cursor, name: str) -> int:
        cursor.execute(
            """
            INSERT INTO ingredients (canonical_name)
            VALUES (%s)
            ON CONFLICT (canonical_name) DO UPDATE SET updated_at = NOW()
            RETURNING id
            """,
            (name,),
        )
        return int(cursor.fetchone()["id"])

    def upsert_recipe(
        self,
        recipe: dict[str, Any],
        *,
        source_id: int,
        source_code: str,
        source_url: str,
        document_id: int | None,
        attribution: str,
        license_policy: str,
        status: str = "reviewed",
    ) -> None:
        fingerprint = content_fingerprint(recipe["name"], recipe["ingredients"])
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO recipes (
                        id, name, summary, cuisine, difficulty, time_minutes,
                        servings, icon, tags, aliases, tips, canonical,
                        content_fingerprint, quality_score, status,
                        source_code, reference_url
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        summary = EXCLUDED.summary,
                        cuisine = EXCLUDED.cuisine,
                        difficulty = EXCLUDED.difficulty,
                        time_minutes = EXCLUDED.time_minutes,
                        servings = EXCLUDED.servings,
                        icon = EXCLUDED.icon,
                        tags = EXCLUDED.tags,
                        aliases = EXCLUDED.aliases,
                        tips = EXCLUDED.tips,
                        canonical = EXCLUDED.canonical,
                        content_fingerprint = EXCLUDED.content_fingerprint,
                        quality_score = EXCLUDED.quality_score,
                        status = EXCLUDED.status,
                        source_code = EXCLUDED.source_code,
                        reference_url = EXCLUDED.reference_url,
                        updated_at = NOW()
                    """,
                    (
                        recipe["id"],
                        recipe["name"],
                        recipe.get("summary", ""),
                        recipe.get("cuisine", "家常菜"),
                        recipe.get("difficulty", "简单"),
                        recipe.get("time_minutes", 30),
                        recipe.get("servings", 2),
                        recipe.get("icon", "🍲"),
                        recipe.get("tags", []),
                        recipe.get("aliases", []),
                        self.Json(recipe.get("tips", [])),
                        self.Json(recipe),
                        fingerprint,
                        recipe.get("quality_score", 0),
                        status,
                        source_code,
                        source_url,
                    ),
                )

                cursor.execute(
                    "DELETE FROM recipe_ingredients WHERE recipe_id = %s",
                    (recipe["id"],),
                )
                for section, key in (
                    ("main", "ingredients"),
                    ("seasoning", "seasonings"),
                ):
                    for position, item in enumerate(recipe.get(key, []), start=1):
                        parsed = parse_amount(item.get("amount", ""))
                        ingredient_id = self._ingredient_id(cursor, item["name"])
                        cursor.execute(
                            """
                            INSERT INTO recipe_ingredients (
                                recipe_id, ingredient_id, section, raw_name,
                                normalized_name, amount_text, quantity, unit,
                                note, position
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                recipe["id"],
                                ingredient_id,
                                section,
                                item["name"],
                                item["name"],
                                item.get("amount", ""),
                                parsed.quantity,
                                parsed.unit,
                                item.get("note"),
                                position,
                            ),
                        )

                cursor.execute(
                    "DELETE FROM recipe_steps WHERE recipe_id = %s",
                    (recipe["id"],),
                )
                for position, instruction in enumerate(
                    recipe.get("steps", []), start=1
                ):
                    cursor.execute(
                        """
                        INSERT INTO recipe_steps
                            (recipe_id, position, instruction)
                        VALUES (%s, %s, %s)
                        """,
                        (recipe["id"], position, instruction),
                    )

                cursor.execute(
                    "DELETE FROM recipe_tags WHERE recipe_id = %s",
                    (recipe["id"],),
                )
                for tag in recipe.get("tags", []):
                    cursor.execute(
                        """
                        INSERT INTO recipe_tags (recipe_id, tag)
                        VALUES (%s, %s)
                        ON CONFLICT DO NOTHING
                        """,
                        (recipe["id"], tag),
                    )

                cursor.execute(
                    "DELETE FROM recipe_aliases WHERE recipe_id = %s",
                    (recipe["id"],),
                )
                for alias in recipe.get("aliases", []):
                    cursor.execute(
                        """
                        INSERT INTO recipe_aliases (recipe_id, alias)
                        VALUES (%s, %s)
                        ON CONFLICT DO NOTHING
                        """,
                        (recipe["id"], alias),
                    )

                cursor.execute(
                    """
                    INSERT INTO recipe_source_links (
                        recipe_id, source_id, document_id, source_url,
                        attribution, license_note
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (recipe_id, source_id, source_url) DO UPDATE SET
                        document_id = EXCLUDED.document_id,
                        retrieved_at = NOW()
                    """,
                    (
                        recipe["id"],
                        source_id,
                        document_id,
                        source_url,
                        attribution,
                        license_policy,
                    ),
                )

                cursor.execute(
                    """
                    SELECT COALESCE(MAX(revision_no), 0) + 1 AS revision_no
                    FROM recipe_revisions
                    WHERE recipe_id = %s
                    """,
                    (recipe["id"],),
                )
                revision_no = int(cursor.fetchone()["revision_no"])
                cursor.execute(
                    """
                    INSERT INTO recipe_revisions (
                        recipe_id, revision_no, status, payload, change_reason
                    )
                    VALUES (%s, %s, %s, %s, 'crawler normalization')
                    """,
                    (
                        recipe["id"],
                        revision_no,
                        status,
                        self.Json(recipe),
                    ),
                )
