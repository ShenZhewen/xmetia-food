from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_user, rate_limit
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.db.session import get_db
from app.models.auth import User
from app.schemas.common import PaginatedResponse, StatsResponse
from app.schemas.recipe import MapRegionsResponse, RecipeCardOut, RecipeDetailOut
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


@router.get("/map/regions", response_model=MapRegionsResponse)
async def map_regions(
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> MapRegionsResponse:
    service = RecipeService(db, cache)
    return await service.get_map_regions()


@router.get("/stats", response_model=StatsResponse)
async def stats(
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> StatsResponse:
    service = RecipeService(db, cache)
    return await service.get_stats()
