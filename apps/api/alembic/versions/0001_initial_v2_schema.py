"""Initial v2 SSOT schema with PostgreSQL triggers, pg_trgm and pgvector support.

Revision ID: 0001_initial_v2
Revises:
Create Date: 2026-12-14
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

import app.models  # noqa: F401
from app.db.base import Base

revision: str = "0001_initial_v2"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPDATED_AT_TABLES = (
    "users",
    "user_identities",
    "dishes",
    "recipes",
    "ingredients",
    "recipe_embeddings",
    "recipe_sources",
    "ingestion_jobs",
    "user_collections",
    "shopping_lists",
    "recipe_notes",
    "recipe_ratings",
    "game_levels",
)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        op.execute("CREATE EXTENSION IF NOT EXISTS citext")
        op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # Create all tables defined in SQLAlchemy 2.0 metadata
    Base.metadata.create_all(bind=bind)

    if is_pg:
        # Generic updated_at trigger
        op.execute(
            """
            CREATE OR REPLACE FUNCTION set_updated_at()
            RETURNS TRIGGER AS $$
            BEGIN
                NEW.updated_at = NOW();
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        for table in UPDATED_AT_TABLES:
            op.execute(
                f"""
                DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table};
                CREATE TRIGGER trg_{table}_updated_at
                BEFORE UPDATE ON {table}
                FOR EACH ROW
                EXECUTE FUNCTION set_updated_at();
                """
            )

        # Trigram & full-text search indexes for fast Chinese/mixed substring + fuzzy matching
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_recipes_name_trgm "
            "ON recipes USING GIN (name gin_trgm_ops)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_recipes_summary_trgm "
            "ON recipes USING GIN (summary gin_trgm_ops)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_dishes_name_trgm "
            "ON dishes USING GIN (canonical_name gin_trgm_ops)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_ingredients_name_trgm "
            "ON ingredients USING GIN (canonical_name gin_trgm_ops)"
        )

        # Add native pgvector column & HNSW index for semantic RAG
        op.execute(
            "ALTER TABLE recipe_embeddings "
            "ADD COLUMN IF NOT EXISTS embedding_vec vector(1024)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_recipe_embeddings_hnsw "
            "ON recipe_embeddings USING hnsw (embedding_vec vector_cosine_ops)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in UPDATED_AT_TABLES:
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
        op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
    Base.metadata.drop_all(bind=bind)
