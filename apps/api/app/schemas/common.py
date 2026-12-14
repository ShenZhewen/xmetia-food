from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    has_more: bool


class StatsResponse(BaseModel):
    dish_count: int
    recipe_count: int
    cuisine_count: int
    ingredient_count: int
    game_level_count: int
    mapped_dish_count: int
    tags: list[dict[str, object]]
