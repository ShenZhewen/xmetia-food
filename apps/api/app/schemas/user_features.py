from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class FavoriteToggleRequest(BaseModel):
    recipe_id: uuid.UUID
    collection_id: uuid.UUID | None = None


class ShoppingListCreateRequest(BaseModel):
    title: str = Field(default="本周买菜清单", min_length=1, max_length=120)


class ShoppingListAddFromRecipeRequest(BaseModel):
    recipe_id: uuid.UUID
    servings_scale: float = Field(default=1.0, gt=0.1, le=20.0)


class ShoppingListItemOut(BaseModel):
    id: uuid.UUID
    recipe_id: uuid.UUID | None = None
    ingredient_name: str
    category: str
    amount_text: str
    quantity: float | None = None
    unit: str | None = None
    checked: bool


class ShoppingListOut(BaseModel):
    id: uuid.UUID
    title: str
    is_archived: bool
    items: list[ShoppingListItemOut]
    updated_at: datetime


class RecipeNoteUpsertRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class RecipeRatingUpsertRequest(BaseModel):
    score: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class GameLevelOut(BaseModel):
    id: uuid.UUID
    level_key: str
    recipe_id: uuid.UUID
    recipe_slug: str
    level_version: int
    title: str
    subtitle: str
    difficulty: str
    estimated_seconds: int
    sort_order: int
    config: dict[str, Any]
    reviewed_by: str | None = None
    review_notes: str = ""
    user_best_score: int | None = None
    user_best_stars: int | None = None


class GameRunSubmitRequest(BaseModel):
    level_id: uuid.UUID
    mode: Literal["normal", "challenge"] = "normal"
    score: int = Field(ge=0, le=100)
    stars: int = Field(ge=0, le=3)
    mistakes_count: int = Field(default=0, ge=0, le=200)
    elapsed_ms: int = Field(default=0, ge=0, le=3_600_000)
    guest_session: str | None = Field(default=None, max_length=128)
    stage_breakdown: dict[str, Any] = Field(default_factory=dict)


class LeaderboardEntryOut(BaseModel):
    rank: int
    display_name: str
    best_score: int
    best_stars: int
    best_elapsed_ms: int
    attempts: int
    updated_at: datetime
