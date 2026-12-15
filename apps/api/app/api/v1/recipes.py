from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_user, rate_limit
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.db.session import get_db
from app.models.auth import User
from app.schemas.common import PaginatedResponse, StatsResponse
from app.schemas.recipe import (
    MapDishesResponse,
    MapOverviewResponse,
    MapRegionsResponse,
    RecipeCardOut,
    RecipeDetailOut,
    RecipeVoteRequest,
    RecipeVoteSummaryOut,
)
from app.services.recipe_service import RecipeService

router = APIRouter(tags=["recipes"])


@router.get(
    "/recipes",
    response_model=PaginatedResponse[RecipeCardOut],
    dependencies=[Depends(rate_limit("recipes_read", guest_limit=120, user_limit=240, window_seconds=60))],
)
async def list_recipes(
    q: str = Query(default="", max_length=120),
    ingredients: list[str] = Query(default=[]),
    tag: str = Query(default="", max_length=64),
    tags: list[str] = Query(default=[]),
    cuisine: str = Query(default="", max_length=64),
    difficulty: str = Query(default="", max_length=16),
    max_minutes: int | None = Query(default=None, ge=1, le=600),
    province: str = Query(default="", max_length=64),
    city: str = Query(default="", max_length=64),
    sort: str = Query(default="rank", pattern="^(rank|time|score|newest)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> PaginatedResponse[RecipeCardOut]:
    service = RecipeService(db, cache)
    return await service.search_recipes(
        q=q,
        ingredients=ingredients,
        tag=tag,
        tags=tags,
        cuisine=cuisine,
        difficulty=difficulty,
        max_minutes=max_minutes,
        province=province,
        city=city,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/recipes/{slug_or_id}", response_model=RecipeDetailOut)
async def get_recipe(
    slug_or_id: str,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> RecipeDetailOut:
    service = RecipeService(db, cache)
    return await service.get_recipe_detail(slug_or_id, user=user)


@router.get("/recipes/{recipe_id}/votes", response_model=RecipeVoteSummaryOut)
async def get_recipe_votes(
    recipe_id: uuid.UUID,
    client_id: str = Query(default="", max_length=96),
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> RecipeVoteSummaryOut:
    service = RecipeService(db, cache)
    return await service.get_recipe_votes(recipe_id, user=user, client_id=client_id)


@router.post("/recipes/{recipe_id}/vote", response_model=RecipeVoteSummaryOut)
async def vote_recipe(
    recipe_id: uuid.UUID,
    payload: RecipeVoteRequest,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> RecipeVoteSummaryOut:
    service = RecipeService(db, cache)
    return await service.cast_recipe_vote(
        recipe_id,
        vote=payload.vote,
        user=user,
        client_id=payload.client_id,
    )


@router.get("/map/regions", response_model=MapRegionsResponse)
async def map_regions(
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> MapRegionsResponse:
    service = RecipeService(db, cache)
    return await service.get_map_regions()


@router.get("/map/overview", response_model=MapOverviewResponse)
async def map_overview(
    scope: str = Query(default="all", pattern="^(all|china|world)$"),
    cuisine: str = Query(default="", max_length=64),
    max_minutes: int | None = Query(default=None, ge=1, le=600),
    min_score: float | None = Query(default=None, ge=0, le=100),
    q: str = Query(default="", max_length=120),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> MapOverviewResponse:
    service = RecipeService(db, cache)
    return await service.get_map_overview(
        scope=scope,
        cuisine=cuisine,
        max_minutes=max_minutes,
        min_score=min_score,
        q=q,
    )


@router.get("/map/dishes", response_model=MapDishesResponse)
async def map_dishes(
    scope: str = Query(default="all", pattern="^(all|china|world)$"),
    region: str = Query(default="", max_length=64),
    country: str = Query(default="", max_length=64),
    province: str = Query(default="", max_length=64),
    city: str = Query(default="", max_length=64),
    cuisine: str = Query(default="", max_length=64),
    max_minutes: int | None = Query(default=None, ge=1, le=600),
    min_score: float | None = Query(default=None, ge=0, le=100),
    q: str = Query(default="", max_length=120),
    sort: str = Query(default="score", pattern="^(score|time|variants)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=16, ge=1, le=48),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> MapDishesResponse:
    service = RecipeService(db, cache)
    return await service.get_map_dishes(
        scope=scope,
        region=region,
        country=country,
        province=province,
        city=city,
        cuisine=cuisine,
        max_minutes=max_minutes,
        min_score=min_score,
        q=q,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/stats", response_model=StatsResponse)
async def stats(
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> StatsResponse:
    service = RecipeService(db, cache)
    return await service.get_stats()
