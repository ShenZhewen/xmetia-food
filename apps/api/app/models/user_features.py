from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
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
    utcnow,
)


class UserCollection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_collections"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_user_collection_name"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class UserFavorite(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "user_favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "recipe_id", name="uq_user_favorite_recipe"),
        Index("ix_user_favorites_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("user_collections.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class ShoppingList(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "shopping_lists"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False, default="本周买菜清单")
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    items: Mapped[list[ShoppingListItem]] = relationship(
        back_populates="shopping_list",
        cascade="all, delete-orphan",
        order_by="ShoppingListItem.created_at",
    )


class ShoppingListItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "shopping_list_items"

    shopping_list_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("shopping_lists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recipe_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="SET NULL"), nullable=True
    )
    ingredient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="其他")
    amount_text: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    checked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")


class RecipeNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "recipe_notes"
    __table_args__ = (UniqueConstraint("user_id", "recipe_id", name="uq_recipe_note_user_recipe"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)


class RecipeRating(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "recipe_ratings"
    __table_args__ = (
        UniqueConstraint("user_id", "recipe_id", name="uq_recipe_rating_user_recipe"),
        CheckConstraint("score >= 1 AND score <= 5", name="rr_score_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")


class GameLevel(UUIDPrimaryKeyMixin, TimestampMixin, OptimisticLockMixin, Base):
    __tablename__ = "game_levels"
    __table_args__ = (
        UniqueConstraint("level_key", "level_version", name="uq_game_levels_key_ver"),
        CheckConstraint("level_version > 0", name="gl_version_pos"),
        CheckConstraint("status IN ('draft', 'reviewed', 'published', 'archived')", name="gl_status"),
        CheckConstraint("difficulty IN ('简单', '中等', '进阶')", name="gl_difficulty"),
        CheckConstraint("estimated_seconds > 0", name="gl_est_pos"),
        Index(
            "uq_game_levels_one_published_per_recipe",
            "recipe_id",
            unique=True,
            postgresql_where=text("status = 'published'"),
            sqlite_where=text("status = 'published'"),
        ),
    )

    level_key: Mapped[str] = mapped_column(String(120), nullable=False)
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    level_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    subtitle: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="简单")
    estimated_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    review_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GameRun(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "game_runs"
    __table_args__ = (
        CheckConstraint("mode IN ('normal', 'challenge')", name="gr_mode"),
        CheckConstraint("score >= 0 AND score <= 100", name="gr_score"),
        CheckConstraint("stars >= 0 AND stars <= 3", name="gr_stars"),
        Index("ix_game_runs_level_score", "level_id", "mode", "score", "elapsed_ms"),
    )

    level_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("game_levels.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    guest_session: Mapped[str | None] = mapped_column(String(128), nullable=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    stars: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mistakes_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class UserGameBest(Base):
    __tablename__ = "user_game_best"
    __table_args__ = (
        CheckConstraint("mode IN ('normal', 'challenge')", name="ugb_mode"),
        Index("ix_user_game_best_leaderboard", "level_id", "mode", "best_score", "best_elapsed_ms"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    level_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("game_levels.id", ondelete="CASCADE"), primary_key=True
    )
    mode: Mapped[str] = mapped_column(String(16), primary_key=True)
    best_score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    best_stars: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    best_elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class RecipeVote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "recipe_votes"
    __table_args__ = (
        CheckConstraint("vote IN (-1, 1)", name="rv_vote_val"),
        UniqueConstraint("recipe_id", "voter_key", name="uq_recipe_vote_voter"),
        Index("ix_recipe_votes_recipe", "recipe_id", "vote"),
    )

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False
    )
    voter_key: Mapped[str] = mapped_column(String(128), nullable=False)
    vote: Mapped[int] = mapped_column(SmallInteger, nullable=False)
