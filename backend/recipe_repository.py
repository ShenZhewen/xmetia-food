from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from postgres_store import Database
from recipe_processing import content_fingerprint, parse_amount


def recipe_fingerprint(recipe: dict[str, Any]) -> str:
    base = content_fingerprint(recipe["name"], recipe["ingredients"])
    variant_key = str(
        recipe.get("variant_key") or f"candidate-{base[:10]}"
    ).strip()
    if variant_key == "classic":
        return base
    return hashlib.sha256(f"{base}::{variant_key}".encode("utf-8")).hexdigest()


def normalized_dish_location(
    recipe: dict[str, Any],
    *,
    required: bool = False,
) -> dict[str, Any]:
    raw = recipe.get("location") or {}
    precision = str(raw.get("precision") or "pending").strip()
    country = str(raw.get("country") or "").strip()
    province = str(raw.get("province") or "").strip()
    city = str(raw.get("city") or "").strip()
    note = str(raw.get("note") or raw.get("geo_note") or "").strip()
    try:
        latitude = float(raw.get("latitude"))
        longitude = float(raw.get("longitude"))
    except (TypeError, ValueError):
        latitude = None
        longitude = None

    complete = (
        precision in {"city", "province", "national"}
        and province
        and city
        and latitude is not None
        and longitude is not None
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    )
    if not complete:
        if required:
            raise ValueError("已发布菜品必须包含完整的地域、精度和经纬度信息")
        return {
            "country": country,
            "province": "",
            "city": "",
            "latitude": None,
            "longitude": None,
            "precision": "pending",
            "note": note or "待补充并审核地域归属",
        }
    return {
        "country": country or "中国",
        "province": province,
        "city": city,
        "latitude": latitude,
        "longitude": longitude,
        "precision": precision,
        "note": note,
    }


def catalog_variant_fields(
    recipe: dict[str, Any],
    *,
    status: str,
) -> dict[str, Any]:
    dish_id = str(recipe.get("dish_id") or recipe["id"]).strip()
    variant_key = str(recipe.get("variant_key") or "classic").strip()
    variant_name = str(recipe.get("variant_name") or "经典").strip()
    published_rank = None
    if status == "published":
        try:
            published_rank = int(recipe.get("published_rank"))
        except (TypeError, ValueError):
            published_rank = None
        if published_rank is None or not 1 <= published_rank <= 4:
            raise ValueError("已发布做法的 published_rank 必须在 1 到 4 之间")
    try:
        review_score = float(recipe.get("approval_score") or 0)
    except (TypeError, ValueError) as error:
        raise ValueError("审核分数必须是数字") from error
    if not 0 <= review_score <= 100:
        raise ValueError("审核分数必须在 0 到 100 之间")
    return {
        "dish_id": dish_id,
        "variant_key": variant_key,
        "variant_name": variant_name,
        "published_rank": published_rank,
        "review_score": review_score,
    }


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
        fingerprint = recipe_fingerprint(recipe)
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id
                    FROM recipes
                    WHERE content_fingerprint = %s
                       OR id = %s
                    LIMIT 1
                    """,
                    (fingerprint, recipe["id"]),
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

    def _ensure_dish(
        self,
        cursor,
        recipe: dict[str, Any],
        *,
        published: bool,
    ) -> str:
        desired_id = str(recipe.get("dish_id") or recipe["id"]).strip()
        location = normalized_dish_location(recipe, required=published)
        cursor.execute(
            """
            SELECT id
            FROM dishes
            WHERE id = %s OR LOWER(canonical_name) = LOWER(%s)
            ORDER BY (id = %s) DESC
            LIMIT 1
            """,
            (desired_id, recipe["name"].strip(), desired_id),
        )
        existing = cursor.fetchone()
        if existing:
            actual_id = str(existing["id"])
            if published:
                cursor.execute(
                    """
                    UPDATE dishes
                    SET canonical_name = %s,
                        summary = %s,
                        cuisine = %s,
                        country = %s,
                        province = %s,
                        city = %s,
                        latitude = %s,
                        longitude = %s,
                        geo_precision = %s,
                        geo_note = %s,
                        aliases = %s,
                        status = 'published',
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (
                        recipe["name"].strip(),
                        recipe.get("summary", ""),
                        recipe.get("cuisine", "家常菜"),
                        location["country"],
                        location["province"],
                        location["city"],
                        location["latitude"],
                        location["longitude"],
                        location["precision"],
                        location["note"],
                        recipe.get("aliases", []),
                        actual_id,
                    ),
                )
            return actual_id

        cursor.execute(
            """
            INSERT INTO dishes (
                id, slug, canonical_name, summary, cuisine,
                country, province, city, latitude, longitude,
                geo_precision, geo_note, aliases, status
            )
            VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s
            )
            """,
            (
                desired_id,
                desired_id,
                recipe["name"].strip(),
                recipe.get("summary", ""),
                recipe.get("cuisine", "家常菜"),
                location["country"],
                location["province"],
                location["city"],
                location["latitude"],
                location["longitude"],
                location["precision"],
                location["note"],
                recipe.get("aliases", []),
                "published" if published else "draft",
            ),
        )
        return desired_id

    def record_review_run(
        self,
        *,
        recipe_id: str,
        dish_id: str,
        reviewer_type: str,
        reviewer_name: str,
        verdict: str,
        scores: dict[str, Any] | None = None,
        rationale: str = "",
        reviewer_model: str | None = None,
    ) -> None:
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO recipe_review_runs (
                        recipe_id, dish_id, reviewer_type, reviewer_name,
                        reviewer_model, verdict, scores, rationale
                    )
                    SELECT %s, %s, %s, %s, %s, %s, %s, %s
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM recipe_review_runs
                        WHERE recipe_id = %s
                          AND reviewer_type = %s
                          AND reviewer_name = %s
                          AND verdict = %s
                    )
                    """,
                    (
                        recipe_id,
                        dish_id,
                        reviewer_type,
                        reviewer_name,
                        reviewer_model,
                        verdict,
                        self.Json(scores or {}),
                        rationale,
                        recipe_id,
                        reviewer_type,
                        reviewer_name,
                        verdict,
                    ),
                )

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
    ) -> str:
        base_fingerprint = content_fingerprint(
            recipe["name"], recipe["ingredients"]
        )
        normalized_recipe = dict(recipe)
        if status != "published" and not normalized_recipe.get("variant_key"):
            normalized_recipe["variant_key"] = (
                f"candidate-{base_fingerprint[:10]}"
            )
            normalized_recipe["variant_name"] = "采集候选"
        fingerprint = recipe_fingerprint(normalized_recipe)
        variant_fields = catalog_variant_fields(normalized_recipe, status=status)
        location = normalized_dish_location(
            normalized_recipe,
            required=status == "published",
        )
        with self.database.connect() as connection:
            with connection.cursor() as cursor:
                dish_id = self._ensure_dish(
                    cursor,
                    normalized_recipe,
                    published=status == "published",
                )
                stored_recipe = dict(normalized_recipe)
                stored_recipe.update(variant_fields)
                stored_recipe["dish_id"] = dish_id
                stored_recipe["dish_name"] = normalized_recipe["name"]
                stored_recipe["location"] = location
                cursor.execute(
                    """
                    INSERT INTO recipes (
                        id, dish_id, variant_key, variant_name,
                        published_rank, review_score,
                        name, summary, cuisine, difficulty, time_minutes,
                        servings, icon, tags, aliases, tips, canonical,
                        content_fingerprint, quality_score, status,
                        source_code, reference_url
                    )
                    VALUES (
                        %s, %s, %s, %s,
                        %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        dish_id = EXCLUDED.dish_id,
                        variant_key = EXCLUDED.variant_key,
                        variant_name = EXCLUDED.variant_name,
                        published_rank = EXCLUDED.published_rank,
                        review_score = EXCLUDED.review_score,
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
                        dish_id,
                        variant_fields["variant_key"],
                        variant_fields["variant_name"],
                        variant_fields["published_rank"],
                        variant_fields["review_score"],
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
                        self.Json(stored_recipe),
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
                        self.Json(stored_recipe),
                    ),
                )
                return dish_id
