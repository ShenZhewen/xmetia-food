BEGIN;

CREATE TABLE IF NOT EXISTS recipe_sources (
    id BIGSERIAL PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    base_url TEXT NOT NULL,
    domain TEXT NOT NULL UNIQUE,
    robots_url TEXT,
    sitemap_url TEXT,
    crawl_delay_seconds NUMERIC(6, 2) NOT NULL DEFAULT 1.0
        CHECK (crawl_delay_seconds >= 0),
    license_policy TEXT NOT NULL DEFAULT 'reference-only',
    terms_url TEXT,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    last_crawled_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS crawl_jobs (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT NOT NULL REFERENCES recipe_sources(id),
    url TEXT NOT NULL,
    job_type TEXT NOT NULL DEFAULT 'recipe'
        CHECK (job_type IN ('recipe', 'category', 'sitemap')),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'skipped')),
    priority SMALLINT NOT NULL DEFAULT 0,
    attempts SMALLINT NOT NULL DEFAULT 0,
    not_before TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_by TEXT,
    locked_at TIMESTAMPTZ,
    http_status INTEGER,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_id, url)
);

CREATE INDEX IF NOT EXISTS idx_crawl_jobs_queue
    ON crawl_jobs (status, not_before, priority DESC, id);
CREATE INDEX IF NOT EXISTS idx_crawl_jobs_source
    ON crawl_jobs (source_id, created_at DESC);

CREATE TABLE IF NOT EXISTS crawl_documents (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT NOT NULL REFERENCES recipe_sources(id),
    job_id BIGINT REFERENCES crawl_jobs(id),
    url TEXT NOT NULL,
    final_url TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    content_type TEXT,
    etag TEXT,
    last_modified TEXT,
    raw_html TEXT,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (url, content_hash)
);

CREATE INDEX IF NOT EXISTS idx_crawl_documents_source
    ON crawl_documents (source_id, fetched_at DESC);

CREATE TABLE IF NOT EXISTS ingredients (
    id BIGSERIAL PRIMARY KEY,
    canonical_name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT '其他',
    aliases TEXT[] NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ingredients_aliases
    ON ingredients USING GIN (aliases);

CREATE TABLE IF NOT EXISTS dishes (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    canonical_name TEXT NOT NULL UNIQUE,
    summary TEXT NOT NULL DEFAULT '',
    cuisine TEXT NOT NULL DEFAULT '家常菜',
    country TEXT NOT NULL DEFAULT '中国',
    province TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    geo_precision TEXT NOT NULL DEFAULT 'pending'
        CHECK (geo_precision IN ('city', 'province', 'national', 'pending')),
    geo_note TEXT NOT NULL DEFAULT '',
    aliases TEXT[] NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'published', 'archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT dishes_latitude_range
        CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    CONSTRAINT dishes_longitude_range
        CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    CONSTRAINT dishes_geo_complete
        CHECK (
            (geo_precision = 'pending' AND latitude IS NULL AND longitude IS NULL)
            OR
            (
                geo_precision <> 'pending'
                AND latitude IS NOT NULL
                AND longitude IS NOT NULL
                AND BTRIM(province) <> ''
                AND BTRIM(city) <> ''
            )
        )
);

CREATE INDEX IF NOT EXISTS idx_dishes_map_published
    ON dishes (status, geo_precision, province, city);

CREATE TABLE IF NOT EXISTS recipes (
    id TEXT PRIMARY KEY,
    dish_id TEXT REFERENCES dishes(id),
    variant_key TEXT NOT NULL DEFAULT 'classic',
    variant_name TEXT NOT NULL DEFAULT '经典',
    published_rank SMALLINT,
    review_score NUMERIC(5, 2) NOT NULL DEFAULT 0,
    name TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    cuisine TEXT NOT NULL DEFAULT '家常菜',
    difficulty TEXT NOT NULL DEFAULT '简单'
        CHECK (difficulty IN ('简单', '中等', '进阶')),
    time_minutes SMALLINT NOT NULL DEFAULT 30 CHECK (time_minutes > 0),
    servings SMALLINT NOT NULL DEFAULT 2 CHECK (servings > 0),
    icon TEXT NOT NULL DEFAULT '🍲',
    tags TEXT[] NOT NULL DEFAULT '{}',
    aliases TEXT[] NOT NULL DEFAULT '{}',
    tips JSONB NOT NULL DEFAULT '[]'::jsonb,
    canonical JSONB NOT NULL,
    content_fingerprint TEXT NOT NULL,
    quality_score NUMERIC(5, 2) NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'reviewed', 'published', 'archived')),
    source_code TEXT,
    reference_url TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_recipes_fingerprint
    ON recipes (content_fingerprint)
    WHERE status <> 'archived';
CREATE INDEX IF NOT EXISTS idx_recipes_published
    ON recipes (status, cuisine, time_minutes);
CREATE INDEX IF NOT EXISTS idx_recipes_tags
    ON recipes USING GIN (tags);
CREATE INDEX IF NOT EXISTS idx_recipes_aliases
    ON recipes USING GIN (aliases);
CREATE INDEX IF NOT EXISTS idx_recipes_canonical
    ON recipes USING GIN (canonical jsonb_path_ops);

-- Idempotent migration for databases created before dishes and recipe variants existed.
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS dish_id TEXT;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS variant_key TEXT;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS variant_name TEXT;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS published_rank SMALLINT;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS review_score NUMERIC(5, 2) NOT NULL DEFAULT 0;
ALTER TABLE dishes ADD COLUMN IF NOT EXISTS country TEXT NOT NULL DEFAULT '中国';

WITH grouped AS (
    SELECT
        LOWER(BTRIM(name)) AS name_key,
        (
            ARRAY_AGG(
                id
                ORDER BY
                    (source_code = 'curated') DESC NULLS LAST,
                    (status = 'published') DESC,
                    quality_score DESC,
                    id
            )
        )[1] AS seed_id
    FROM recipes
    GROUP BY LOWER(BTRIM(name))
),
seeds AS (
    SELECT
        grouped.name_key,
        recipes.name,
        recipes.summary,
        recipes.cuisine,
        recipes.aliases,
        recipes.source_code
    FROM grouped
    JOIN recipes ON recipes.id = grouped.seed_id
)
INSERT INTO dishes (
    id,
    slug,
    canonical_name,
    summary,
    cuisine,
    aliases,
    status,
    geo_precision,
    geo_note
)
SELECT
    'dish-' || MD5(seeds.name_key),
    'legacy-' || LEFT(MD5(seeds.name_key), 12),
    BTRIM(seeds.name),
    seeds.summary,
    seeds.cuisine,
    seeds.aliases,
    CASE WHEN seeds.source_code = 'curated' THEN 'published' ELSE 'draft' END,
    'pending',
    '待补充并审核地域归属'
FROM seeds
WHERE NOT EXISTS (
    SELECT 1
    FROM dishes
    WHERE LOWER(dishes.canonical_name) = LOWER(BTRIM(seeds.name))
)
ON CONFLICT (id) DO NOTHING;

UPDATE recipes AS r
SET dish_id = d.id
FROM dishes AS d
WHERE r.dish_id IS NULL
  AND LOWER(d.canonical_name) = LOWER(BTRIM(r.name));

WITH per_dish AS (
    SELECT
        id,
        ROW_NUMBER() OVER (
            PARTITION BY dish_id
            ORDER BY
                (status = 'published') DESC,
                quality_score DESC,
                id
        ) AS dish_position
    FROM recipes
    WHERE dish_id IS NOT NULL
)
UPDATE recipes AS r
SET
    variant_key = COALESCE(
        NULLIF(r.variant_key, ''),
        CASE WHEN p.dish_position = 1 THEN 'classic' ELSE 'legacy-' || p.dish_position END
    ),
    variant_name = COALESCE(
        NULLIF(r.variant_name, ''),
        CASE WHEN p.dish_position = 1 THEN '经典' ELSE '备选 ' || p.dish_position END
    )
FROM per_dish AS p
WHERE r.id = p.id;

WITH published_positions AS (
    SELECT
        id,
        ROW_NUMBER() OVER (
            PARTITION BY dish_id
            ORDER BY quality_score DESC, id
        ) AS publish_position
    FROM recipes
    WHERE status = 'published'
      AND dish_id IS NOT NULL
)
UPDATE recipes AS r
SET
    published_rank = CASE
        WHEN r.published_rank IS NULL AND p.publish_position <= 4
            THEN p.publish_position
        ELSE r.published_rank
    END,
    status = CASE
        WHEN r.published_rank IS NULL AND p.publish_position > 4
            THEN 'archived'
        ELSE r.status
    END
FROM published_positions AS p
WHERE r.id = p.id;

UPDATE recipes
SET variant_key = 'classic'
WHERE variant_key IS NULL OR BTRIM(variant_key) = '';

UPDATE recipes
SET variant_name = '经典'
WHERE variant_name IS NULL OR BTRIM(variant_name) = '';

-- Auto-collected legacy rows must pass review before they can consume one of
-- the four published positions. They remain available as review candidates.
UPDATE recipes
SET
    status = 'reviewed',
    published_rank = NULL
WHERE status = 'published'
  AND source_code IS DISTINCT FROM 'curated';

ALTER TABLE recipes ALTER COLUMN dish_id SET NOT NULL;
ALTER TABLE recipes ALTER COLUMN variant_key SET DEFAULT 'classic';
ALTER TABLE recipes ALTER COLUMN variant_key SET NOT NULL;
ALTER TABLE recipes ALTER COLUMN variant_name SET DEFAULT '经典';
ALTER TABLE recipes ALTER COLUMN variant_name SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'recipes_dish_id_fkey'
    ) THEN
        ALTER TABLE recipes
            ADD CONSTRAINT recipes_dish_id_fkey
            FOREIGN KEY (dish_id) REFERENCES dishes(id);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'recipes_published_rank_range'
    ) THEN
        ALTER TABLE recipes
            ADD CONSTRAINT recipes_published_rank_range
            CHECK (published_rank IS NULL OR published_rank BETWEEN 1 AND 4);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'recipes_published_requires_rank'
    ) THEN
        ALTER TABLE recipes
            ADD CONSTRAINT recipes_published_requires_rank
            CHECK (status <> 'published' OR published_rank IS NOT NULL);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'recipes_review_score_range'
    ) THEN
        ALTER TABLE recipes
            ADD CONSTRAINT recipes_review_score_range
            CHECK (review_score >= 0 AND review_score <= 100);
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS idx_recipes_dish_variant_active
    ON recipes (dish_id, variant_key)
    WHERE dish_id IS NOT NULL AND status <> 'archived';

-- A dish can publish at most four variants because published_rank is unique and limited to 1..4.
CREATE UNIQUE INDEX IF NOT EXISTS idx_recipes_dish_published_rank
    ON recipes (dish_id, published_rank)
    WHERE status = 'published' AND dish_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS recipe_ingredients (
    id BIGSERIAL PRIMARY KEY,
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    ingredient_id BIGINT REFERENCES ingredients(id),
    section TEXT NOT NULL DEFAULT 'main'
        CHECK (section IN ('main', 'seasoning')),
    raw_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    amount_text TEXT NOT NULL DEFAULT '',
    quantity NUMERIC(12, 3),
    unit TEXT,
    note TEXT,
    position SMALLINT NOT NULL,
    UNIQUE (recipe_id, section, position)
);

CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_recipe
    ON recipe_ingredients (recipe_id, section, position);
CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_ingredient
    ON recipe_ingredients (ingredient_id);

CREATE TABLE IF NOT EXISTS recipe_steps (
    id BIGSERIAL PRIMARY KEY,
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    position SMALLINT NOT NULL,
    instruction TEXT NOT NULL,
    duration_seconds INTEGER,
    temperature_c NUMERIC(6, 2),
    safety_note TEXT,
    UNIQUE (recipe_id, position)
);

CREATE TABLE IF NOT EXISTS recipe_tags (
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (recipe_id, tag)
);

CREATE INDEX IF NOT EXISTS idx_recipe_tags_tag
    ON recipe_tags (tag);

CREATE TABLE IF NOT EXISTS recipe_aliases (
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    PRIMARY KEY (recipe_id, alias)
);

CREATE TABLE IF NOT EXISTS recipe_source_links (
    id BIGSERIAL PRIMARY KEY,
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    source_id BIGINT NOT NULL REFERENCES recipe_sources(id),
    document_id BIGINT REFERENCES crawl_documents(id),
    source_url TEXT NOT NULL,
    attribution TEXT,
    license_note TEXT,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (recipe_id, source_id, source_url)
);

CREATE TABLE IF NOT EXISTS recipe_revisions (
    id BIGSERIAL PRIMARY KEY,
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    revision_no INTEGER NOT NULL,
    status TEXT NOT NULL,
    payload JSONB NOT NULL,
    change_reason TEXT,
    created_by TEXT NOT NULL DEFAULT 'crawler',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (recipe_id, revision_no)
);

CREATE TABLE IF NOT EXISTS recipe_review_runs (
    id BIGSERIAL PRIMARY KEY,
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    dish_id TEXT REFERENCES dishes(id) ON DELETE SET NULL,
    reviewer_type TEXT NOT NULL
        CHECK (reviewer_type IN ('ai', 'editorial', 'human')),
    reviewer_name TEXT NOT NULL,
    reviewer_model TEXT,
    verdict TEXT NOT NULL
        CHECK (verdict IN ('approve', 'reject', 'merge', 'needs_revision')),
    scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    rationale TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_recipe_review_runs_recipe
    ON recipe_review_runs (recipe_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recipe_review_runs_dish
    ON recipe_review_runs (dish_id, verdict, created_at DESC);

CREATE TABLE IF NOT EXISTS game_levels (
    id BIGSERIAL PRIMARY KEY,
    level_key TEXT NOT NULL,
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version > 0),
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'reviewed', 'published', 'archived')),
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    difficulty TEXT NOT NULL DEFAULT '简单'
        CHECK (difficulty IN ('简单', '中等', '进阶')),
    estimated_seconds INTEGER NOT NULL DEFAULT 180
        CHECK (estimated_seconds > 0),
    sort_order INTEGER NOT NULL DEFAULT 100,
    config JSONB NOT NULL,
    reviewed_by TEXT,
    review_notes TEXT NOT NULL DEFAULT '',
    reviewed_at TIMESTAMPTZ,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (level_key, version)
);

-- A concrete recipe variant may have many draft/reviewed versions,
-- but only one version can be visible to players at a time.
CREATE UNIQUE INDEX IF NOT EXISTS idx_game_levels_one_published_per_recipe
    ON game_levels (recipe_id)
    WHERE status = 'published';

CREATE INDEX IF NOT EXISTS idx_game_levels_status
    ON game_levels (status, recipe_id);

CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id TEXT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id BIGSERIAL PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    mode TEXT,
    recipe_id TEXT REFERENCES recipes(id) ON DELETE SET NULL,
    recipe_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session
    ON chat_messages (session_id, id);

INSERT INTO recipe_sources (
    code,
    name,
    base_url,
    domain,
    robots_url,
    sitemap_url,
    crawl_delay_seconds,
    license_policy,
    terms_url,
    enabled
) VALUES (
    'douguo',
    '豆果美食',
    'https://www.douguo.com',
    'www.douguo.com',
    'https://www.douguo.com/robots.txt',
    'https://www.douguo.com/sitemap.xml',
    4.0,
    'reference-only',
    'https://www.douguo.com',
    TRUE
) ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    base_url = EXCLUDED.base_url,
    domain = EXCLUDED.domain,
    robots_url = EXCLUDED.robots_url,
    sitemap_url = EXCLUDED.sitemap_url,
    crawl_delay_seconds = GREATEST(recipe_sources.crawl_delay_seconds, EXCLUDED.crawl_delay_seconds),
    license_policy = EXCLUDED.license_policy,
    updated_at = NOW();

INSERT INTO recipe_sources (
    code,
    name,
    base_url,
    domain,
    robots_url,
    sitemap_url,
    crawl_delay_seconds,
    license_policy,
    terms_url,
    enabled
) VALUES (
    'douguo-mobile',
    '豆果美食移动版',
    'https://m.douguo.com',
    'm.douguo.com',
    'http://m.douguo.com/robots.txt',
    'https://www.douguo.com/sitemap/m/sitemap.xml',
    4.0,
    'reference-only',
    'https://www.douguo.com',
    TRUE
) ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    base_url = EXCLUDED.base_url,
    domain = EXCLUDED.domain,
    robots_url = EXCLUDED.robots_url,
    crawl_delay_seconds = GREATEST(recipe_sources.crawl_delay_seconds, EXCLUDED.crawl_delay_seconds),
    updated_at = NOW();

COMMIT;
