from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    GUID,
    Base,
    JSONType,
    OptimisticLockMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class Dish(UUIDPrimaryKeyMixin, TimestampMixin, OptimisticLockMixin, Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(
            "geo_precision IN ('city', 'province', 'national', 'pending')",
            name="dishes_geo_precision",
        ),
        CheckConstraint("status IN ('draft', 'published', 'archived')", name="dishes_status"),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)",
            name="dishes_latitude_range",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="dishes_longitude_range",
        ),
        CheckConstraint(
            "(geo_precision = 'pending' AND latitude IS NULL AND longitude IS NULL) OR "
            "(geo_precision <> 'pending' AND latitude IS NOT NULL AND longitude IS NOT NULL "
            "AND TRIM(province) <> '' AND TRIM(city) <> '')",
            name="dishes_geo_complete",
        ),
        Index("ix_dishes_map_published", "status", "geo_precision", "province", "city"),
    )

    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    canonical_name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cuisine: Mapped[str] = mapped_column(String(64), nullable=False, default="家常菜")
    province: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    city: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geo_precision: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    geo_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    aliases: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    cover_media_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    recipes: Mapped[list[Recipe]] = relationship(back_populates="dish")


class Recipe(UUIDPrimaryKeyMixin, TimestampMixin, OptimisticLockMixin, Base):
    """Normalized SSOT recipe variant (max 4 published variants per dish)."""

    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint("difficulty IN ('简单', '中等', '进阶')", name="recipes_difficulty"),
        CheckConstraint("time_minutes > 0", name="recipes_time_positive"),
        CheckConstraint("servings > 0", name="recipes_servings_positive"),
        CheckConstraint(
            "status IN ('draft', 'reviewed', 'published', 'archived')",
            name="recipes_status",
        ),
        CheckConstraint(
            "published_rank IS NULL OR (published_rank >= 1 AND published_rank <= 4)",
            name="recipes_published_rank_range",
        ),
        CheckConstraint(
            "status <> 'published' OR published_rank IS NOT NULL",
            name="recipes_published_requires_rank",
        ),
        CheckConstraint(
            "review_score >= 0 AND review_score <= 100",
            name="recipes_review_score_range",
        ),
        Index(
            "uq_recipes_dish_published_rank",
            "dish_id",
            "published_rank",
            unique=True,
            postgresql_where=text("status = 'published'"),
            sqlite_where=text("status = 'published'"),
        ),
        Index(
            "uq_recipes_dish_variant_active",
            "dish_id",
            "variant_key",
            unique=True,
            postgresql_where=text("status <> 'archived'"),
            sqlite_where=text("status <> 'archived'"),
        ),
        Index(
            "uq_recipes_fingerprint_active",
            "content_fingerprint",
            unique=True,
            postgresql_where=text("status <> 'archived'"),
            sqlite_where=text("status <> 'archived'"),
        ),
        Index("ix_recipes_published_filter", "status", "cuisine", "difficulty", "time_minutes"),
    )

    dish_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("dishes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    legacy_id: Mapped[str | None] = mapped_column(String(160), nullable=True, unique=True)
    variant_key: Mapped[str] = mapped_column(String(64), nullable=False, default="classic")
    variant_name: Mapped[str] = mapped_column(String(64), nullable=False, default="经典")
    published_rank: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    review_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))
    quality_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))

    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cuisine: Mapped[str] = mapped_column(String(64), nullable=False, default="家常菜")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="简单")
    time_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=30)
    servings: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    icon: Mapped[str] = mapped_column(String(16), nullable=False, default="🍲")
    tips: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)

    content_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    source_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reference_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_media_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    dish: Mapped[Dish] = relationship(back_populates="recipes")
    ingredients: Mapped[list[RecipeIngredient]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeIngredient.position",
    )
    steps: Mapped[list[RecipeStep]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeStep.position",
    )
    tag_links: Mapped[list[RecipeTag]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
    )
    alias_links: Mapped[list[RecipeAlias]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
    )


class Ingredient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ingredients"

    canonical_name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="其他")
    aliases: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    nutrition_per_100g: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)


class RecipeIngredient(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "recipe_ingredients"
    __table_args__ = (
        CheckConstraint("section IN ('main', 'seasoning', 'garnish')", name="ri_section"),
        UniqueConstraint("recipe_id", "section", "position", name="uq_recipe_ingredients_pos"),
        Index("ix_recipe_ingredients_lookup", "recipe_id", "section", "position"),
        Index("ix_recipe_ingredients_norm", "normalized_name"),
    )

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False
    )
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("ingredients.id", ondelete="SET NULL"), nullable=True, index=True
    )
    section: Mapped[str] = mapped_column(String(16), nullable=False, default="main")
    raw_name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    amount_text: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(String(160), nullable=True)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    ingredient: Mapped[Ingredient | None] = relationship()


class RecipeStep(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "recipe_steps"
    __table_args__ = (
        UniqueConstraint("recipe_id", "position", name="uq_recipe_steps_pos"),
        CheckConstraint(
            "heat_level IS NULL OR heat_level IN ('low', 'medium', 'high')",
            name="rs_heat_level",
        ),
    )

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    heat_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    safety_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )

    recipe: Mapped[Recipe] = relationship(back_populates="steps")


class Tag(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="general")


class RecipeTag(Base):
    __tablename__ = "recipe_tags"

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True
    )

    recipe: Mapped[Recipe] = relationship(back_populates="tag_links")
    tag: Mapped[Tag] = relationship()


class RecipeAlias(Base):
    __tablename__ = "recipe_aliases"

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    alias: Mapped[str] = mapped_column(String(160), primary_key=True, index=True)

    recipe: Mapped[Recipe] = relationship(back_populates="alias_links")


class RecipeEmbedding(TimestampMixin, Base):
    """Stores vector embeddings for semantic RAG search (PG pgvector in Alembic)."""

    __tablename__ = "recipe_embeddings"

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(JSONType, nullable=False, default=list)
