from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LocationOut(BaseModel):
    province: str = ""
    city: str = ""
    latitude: float | None = None
    longitude: float | None = None
    precision: Literal["city", "province", "national", "pending"] = "pending"
    note: str = ""


class IngredientItemOut(BaseModel):
    name: str
    normalized_name: str
    amount: str
    quantity: float | None = None
    unit: str | None = None
    section: Literal["main", "seasoning", "garnish"] = "main"
    note: str | None = None


class StepItemOut(BaseModel):
    position: int
    instruction: str
    duration_seconds: int | None = None
    temperature_c: float | None = None
    heat_level: Literal["low", "medium", "high"] | None = None
    safety_note: str | None = None
    media_url: str | None = None


class VariantSummaryOut(BaseModel):
    id: uuid.UUID
    slug: str
    variant_key: str
    variant_name: str
    published_rank: int | None = None
    time_minutes: int
    difficulty: str


class RecipeCardOut(BaseModel):
    id: uuid.UUID
    dish_id: uuid.UUID
    slug: str
    dish_slug: str
    dish_name: str
    name: str
    summary: str
    cuisine: str
    difficulty: str
    time_minutes: int
    servings: int
    icon: str
    variant_key: str
    variant_name: str
    published_rank: int | None = None
    review_score: float = 0.0
    tags: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    cover_url: str | None = None
    location: LocationOut | None = None


class RecipeDetailOut(RecipeCardOut):
    ingredients: list[IngredientItemOut] = Field(default_factory=list)
    seasonings: list[IngredientItemOut] = Field(default_factory=list)
    steps: list[StepItemOut] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
    variants: list[VariantSummaryOut] = Field(default_factory=list)
    source_code: str | None = None
    reference_url: str | None = None
    is_favorited: bool = False
    rating_avg: float | None = None
    rating_count: int = 0
    updated_at: datetime


class MapDishItem(BaseModel):
    dish_id: uuid.UUID
    dish_slug: str
    name: str
    cuisine: str
    summary: str
    primary_recipe_slug: str
    icon: str
    time_minutes: int
    variant_count: int


class MapRegionMarker(BaseModel):
    id: str
    province: str
    city: str
    latitude: float
    longitude: float
    precision: Literal["city", "province", "national"]
    note: str
    dish_count: int
    dishes: list[MapDishItem]


class MapRegionsResponse(BaseModel):
    markers: list[MapRegionMarker]
    total_mapped_dishes: int


class MapRegionAggregate(BaseModel):
    name: str
    dish_count: int
    city_count: int
    top_cuisines: list[str] = Field(default_factory=list)
    sample_dishes: list[str] = Field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None


class MapCityBubble(BaseModel):
    id: str
    country: str
    province: str
    city: str
    latitude: float
    longitude: float
    dish_count: int
    top_cuisines: list[str] = Field(default_factory=list)
    cultural_tags: list[str] = Field(default_factory=list)
    sample_dishes: list[str] = Field(default_factory=list)


class MapOverviewResponse(BaseModel):
    scope: Literal["all", "china", "world"]
    total_dishes: int
    total_regions: int
    total_cities: int
    regions: list[MapRegionAggregate]
    cities: list[MapCityBubble]
    available_cuisines: list[str] = Field(default_factory=list)


class MapDishCardOut(BaseModel):
    dish_id: uuid.UUID
    dish_slug: str
    name: str
    cuisine: str
    summary: str
    primary_recipe_slug: str
    cover_url: str | None = None
    icon: str
    time_minutes: int
    difficulty: str = "简单"
    review_score: float = 0.0
    variant_count: int
    country: str = "中国"
    province: str = ""
    city: str = ""
    cultural_region: str = ""
    geo_note: str = ""


class MapDishesResponse(BaseModel):
    items: list[MapDishCardOut]
    total: int
    page: int
    page_size: int
    region_title: str = ""
    region_subtitle: str = ""
    top_cuisines: list[str] = Field(default_factory=list)


class AdminReviewRequest(BaseModel):
    verdict: Literal["approve", "reject", "merge", "needs_revision"]
    review_score: float = Field(ge=0, le=100)
    published_rank: int | None = Field(default=None, ge=1, le=4)
    rationale: str = ""
    publish: bool = False


class AdminDishGeoUpdate(BaseModel):
    province: str
    city: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    geo_precision: Literal["city", "province", "national"]
    geo_note: str = ""
    status: Literal["draft", "published", "archived"] = "published"


class RecipeVoteRequest(BaseModel):
    vote: Literal["up", "down", "none"]
    client_id: str = Field(default="", max_length=96)


class RecipeVoteSummaryOut(BaseModel):
    likes_count: int = 0
    dislikes_count: int = 0
    user_vote: Literal["up", "down", "none"] = "none"
