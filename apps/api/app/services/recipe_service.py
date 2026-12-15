from __future__ import annotations

import contextlib
import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.redis_client import CacheAndRateLimitService
from app.models.auth import AuditLog, User
from app.models.ingestion import RecipeReviewRun
from app.models.media import MediaAsset
from app.models.recipe import (
    Dish,
    Ingredient,
    Recipe,
    RecipeAlias,
    RecipeIngredient,
    RecipeTag,
    Tag,
)
from app.models.user_features import GameLevel, RecipeRating, UserFavorite
from app.schemas.common import PaginatedResponse, StatsResponse
from app.schemas.recipe import (
    AdminDishGeoUpdate,
    AdminReviewRequest,
    IngredientItemOut,
    LocationOut,
    MapDishItem,
    MapRegionMarker,
    MapRegionsResponse,
    RecipeCardOut,
    RecipeDetailOut,
    StepItemOut,
    VariantSummaryOut,
)


def _build_location(dish: Dish) -> LocationOut | None:
    if not dish.geo_precision:
        return None
    return LocationOut(
        province=dish.province,
        city=dish.city,
        latitude=dish.latitude,
        longitude=dish.longitude,
        precision=dish.geo_precision,  # type: ignore[arg-type]
        note=dish.geo_note,
    )


class RecipeService:
    """SSOT relational recipe & hybrid search service with Redis read-through cache."""

    def __init__(self, db: AsyncSession, cache: CacheAndRateLimitService) -> None:
        self.db = db
        self.cache = cache

    async def search_recipes(
        self,
        *,
        q: str = "",
        ingredients: list[str] | None = None,
        tag: str = "",
        cuisine: str = "",
        difficulty: str = "",
        max_minutes: int | None = None,
        province: str = "",
        city: str = "",
        sort: str = "rank",
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[RecipeCardOut]:
        filters = [
            Recipe.status == "published",
            Recipe.deleted_at.is_(None),
            Dish.status == "published",
            Dish.deleted_at.is_(None),
        ]

        if cuisine.strip():
            filters.append(Recipe.cuisine == cuisine.strip())
        if difficulty.strip():
            filters.append(Recipe.difficulty == difficulty.strip())
        if max_minutes is not None and max_minutes > 0:
            filters.append(Recipe.time_minutes <= max_minutes)
        if province.strip():
            filters.append(Dish.province == province.strip())
        if city.strip():
            filters.append(Dish.city == city.strip())

        if tag.strip():
            tag_subq = (
                select(RecipeTag.recipe_id)
                .join(Tag, Tag.id == RecipeTag.tag_id)
                .where(Tag.name == tag.strip())
            )
            filters.append(Recipe.id.in_(tag_subq))

        clean_ingredients = [item.strip() for item in (ingredients or []) if item.strip()]
        for ing in clean_ingredients:
            ing_subq = select(RecipeIngredient.recipe_id).where(
                or_(
                    RecipeIngredient.normalized_name.ilike(f"%{ing}%"),
                    RecipeIngredient.raw_name.ilike(f"%{ing}%"),
                )
            )
            filters.append(Recipe.id.in_(ing_subq))

        query_text = q.strip()
        if query_text:
            tokens = [tok for tok in query_text.replace("，", " ").replace(",", " ").split() if tok]
            for tok in tokens:
                pattern = f"%{tok}%"
                alias_subq = select(RecipeAlias.recipe_id).where(RecipeAlias.alias.ilike(pattern))
                ing_subq = select(RecipeIngredient.recipe_id).where(
                    or_(
                        RecipeIngredient.normalized_name.ilike(pattern),
                        RecipeIngredient.raw_name.ilike(pattern),
                    )
                )
                tag_subq = (
                    select(RecipeTag.recipe_id)
                    .join(Tag, Tag.id == RecipeTag.tag_id)
                    .where(Tag.name.ilike(pattern))
                )
                filters.append(
                    or_(
                        Recipe.name.ilike(pattern),
                        Recipe.summary.ilike(pattern),
                        Recipe.cuisine.ilike(pattern),
                        Dish.canonical_name.ilike(pattern),
                        Dish.province.ilike(pattern),
                        Dish.city.ilike(pattern),
                        Recipe.id.in_(alias_subq),
                        Recipe.id.in_(ing_subq),
                        Recipe.id.in_(tag_subq),
                    )
                )

        where_clause = and_(*filters)
        total_res = await self.db.execute(
            select(func.count(Recipe.id)).join(Dish, Dish.id == Recipe.dish_id).where(where_clause)
        )
        total = int(total_res.scalar_one())

        order_by = [Dish.canonical_name.asc(), Recipe.published_rank.asc()]
        if sort == "time":
            order_by = [Recipe.time_minutes.asc(), Recipe.review_score.desc()]
        elif sort == "score":
            order_by = [Recipe.review_score.desc(), Recipe.published_rank.asc()]
        elif sort == "newest":
            order_by = [Recipe.created_at.desc()]

        stmt = (
            select(Recipe)
            .join(Dish, Dish.id == Recipe.dish_id)
            .where(where_clause)
            .options(
                selectinload(Recipe.dish),
                selectinload(Recipe.tag_links).selectinload(RecipeTag.tag),
                selectinload(Recipe.alias_links),
            )
            .order_by(*order_by)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        cover_map = await self._load_media_urls([r.cover_media_id for r in rows if r.cover_media_id])

        items = [self._to_card(r, cover_map) for r in rows]
        return PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    async def get_recipe_detail(
        self,
        slug_or_id: str,
        *,
        user: User | None = None,
    ) -> RecipeDetailOut:
        cache_key = f"recipe:detail:{slug_or_id}"
        cached = await self.cache.get_json(cache_key)
        if cached is not None:
            detail = RecipeDetailOut.model_validate(cached)
            if user is not None:
                detail.is_favorited = await self._is_favorited(user.id, detail.id)
            return detail

        lookup_filters = [Recipe.slug == slug_or_id, Recipe.legacy_id == slug_or_id]
        with contextlib.suppress(ValueError):
            lookup_filters.append(Recipe.id == uuid.UUID(slug_or_id))

        stmt = (
            select(Recipe)
            .where(or_(*lookup_filters), Recipe.deleted_at.is_(None))
            .options(
                selectinload(Recipe.dish),
                selectinload(Recipe.ingredients),
                selectinload(Recipe.steps),
                selectinload(Recipe.tag_links).selectinload(RecipeTag.tag),
                selectinload(Recipe.alias_links),
            )
        )
        recipe = (await self.db.execute(stmt)).scalar_one_or_none()
        if recipe is None or recipe.status != "published":
            raise AppError("RECIPE_NOT_FOUND", "未找到该菜谱", status_code=404)

        variants_res = await self.db.execute(
            select(Recipe)
            .where(
                Recipe.dish_id == recipe.dish_id,
                Recipe.status == "published",
                Recipe.deleted_at.is_(None),
            )
            .order_by(Recipe.published_rank.asc(), Recipe.id.asc())
        )
        variants = [
            VariantSummaryOut(
                id=v.id,
                slug=v.slug,
                variant_key=v.variant_key,
                variant_name=v.variant_name,
                published_rank=v.published_rank,
                time_minutes=v.time_minutes,
                difficulty=v.difficulty,
            )
            for v in variants_res.scalars().all()
        ]

        media_ids = [m for m in [recipe.cover_media_id, *(s.media_id for s in recipe.steps)] if m]
        media_map = await self._load_media_urls(media_ids)

        rating_res = await self.db.execute(
            select(func.avg(RecipeRating.score), func.count(RecipeRating.id)).where(
                RecipeRating.recipe_id == recipe.id
            )
        )
        avg_score, rating_count = rating_res.one()

        main_ings: list[IngredientItemOut] = []
        seasonings: list[IngredientItemOut] = []
        for item in sorted(recipe.ingredients, key=lambda x: x.position):
            dto = IngredientItemOut(
                name=item.raw_name,
                normalized_name=item.normalized_name,
                amount=item.amount_text,
                quantity=float(item.quantity) if item.quantity is not None else None,
                unit=item.unit,
                section=item.section,  # type: ignore[arg-type]
                note=item.note,
            )
            if item.section == "seasoning":
                seasonings.append(dto)
            else:
                main_ings.append(dto)

        steps = [
            StepItemOut(
                position=s.position,
                instruction=s.instruction,
                duration_seconds=s.duration_seconds,
                temperature_c=float(s.temperature_c) if s.temperature_c is not None else None,
                heat_level=s.heat_level,  # type: ignore[arg-type]
                safety_note=s.safety_note,
                media_url=media_map.get(s.media_id) if s.media_id else None,
            )
            for s in sorted(recipe.steps, key=lambda x: x.position)
        ]

        card = self._to_card(recipe, media_map)
        detail = RecipeDetailOut(
            **card.model_dump(),
            ingredients=main_ings,
            seasonings=seasonings,
            steps=steps,
            tips=list(recipe.tips or []),
            variants=variants,
            source_code=recipe.source_code,
            reference_url=recipe.reference_url,
            is_favorited=False,
            rating_avg=round(float(avg_score), 2) if avg_score is not None else None,
            rating_count=int(rating_count or 0),
            updated_at=recipe.updated_at,
        )
        await self.cache.set_json(cache_key, detail.model_dump(mode="json"), ttl_seconds=300)
        if user is not None:
            detail.is_favorited = await self._is_favorited(user.id, detail.id)
        return detail

    async def get_map_regions(self) -> MapRegionsResponse:
        cached = await self.cache.get_json("map:regions")
        if cached is not None:
            return MapRegionsResponse.model_validate(cached)

        stmt = (
            select(Dish)
            .where(
                Dish.status == "published",
                Dish.deleted_at.is_(None),
                Dish.geo_precision != "pending",
                Dish.latitude.is_not(None),
                Dish.longitude.is_not(None),
            )
            .options(selectinload(Dish.recipes))
            .order_by(Dish.province.asc(), Dish.city.asc(), Dish.canonical_name.asc())
        )
        dishes = (await self.db.execute(stmt)).scalars().all()
        grouped: dict[tuple[str, str, str], list[Dish]] = defaultdict(list)
        for dish in dishes:
            grouped[(dish.province, dish.city, dish.geo_precision)].append(dish)

        markers: list[MapRegionMarker] = []
        total_mapped = 0
        for (province, city, precision), group in grouped.items():
            dish_items: list[MapDishItem] = []
            for d in group:
                published_variants = sorted(
                    [r for r in d.recipes if r.status == "published" and r.deleted_at is None],
                    key=lambda r: (r.published_rank or 99, str(r.id)),
                )
                if not published_variants:
                    continue
                primary = published_variants[0]
                dish_items.append(
                    MapDishItem(
                        dish_id=d.id,
                        dish_slug=d.slug,
                        name=d.canonical_name,
                        cuisine=d.cuisine,
                        summary=d.summary or primary.summary,
                        primary_recipe_slug=primary.slug,
                        icon=primary.icon,
                        time_minutes=primary.time_minutes,
                        variant_count=len(published_variants),
                    )
                )
            if not dish_items:
                continue
            total_mapped += len(dish_items)
            first = group[0]
            markers.append(
                MapRegionMarker(
                    id=f"{province}-{city}-{precision}",
                    province=province,
                    city=city,
                    latitude=float(first.latitude or 0),
                    longitude=float(first.longitude or 0),
                    precision=precision,  # type: ignore[arg-type]
                    note=first.geo_note,
                    dish_count=len(dish_items),
                    dishes=dish_items,
                )
            )

        response = MapRegionsResponse(markers=markers, total_mapped_dishes=total_mapped)
        await self.cache.set_json("map:regions", response.model_dump(mode="json"), ttl_seconds=300)
        return response

    async def get_stats(self) -> StatsResponse:
        cached = await self.cache.get_json("stats:overview")
        if cached is not None:
            return StatsResponse.model_validate(cached)

        dish_count = int(
            (
                await self.db.execute(
                    select(func.count(Dish.id)).where(
                        Dish.status == "published", Dish.deleted_at.is_(None)
                    )
                )
            ).scalar_one()
        )
        recipe_count = int(
            (
                await self.db.execute(
                    select(func.count(Recipe.id)).where(
                        Recipe.status == "published", Recipe.deleted_at.is_(None)
                    )
                )
            ).scalar_one()
        )
        cuisine_count = int(
            (
                await self.db.execute(
                    select(func.count(func.distinct(Recipe.cuisine))).where(
                        Recipe.status == "published", Recipe.deleted_at.is_(None)
                    )
                )
            ).scalar_one()
        )
        all_ings = (await self.db.execute(select(Ingredient.nutrition_per_100g))).scalars().all()
        ingredient_count = sum(
            1
            for meta in all_ings
            if not (isinstance(meta, dict) and meta.get("review_status") == "pending")
        )
        game_level_count = int(
            (
                await self.db.execute(
                    select(func.count(GameLevel.id)).where(GameLevel.status == "published")
                )
            ).scalar_one()
        )
        mapped_dish_count = int(
            (
                await self.db.execute(
                    select(func.count(Dish.id)).where(
                        Dish.status == "published",
                        Dish.geo_precision != "pending",
                        Dish.deleted_at.is_(None),
                    )
                )
            ).scalar_one()
        )
        tag_rows = (
            await self.db.execute(
                select(Tag.name, func.count(RecipeTag.recipe_id))
                .join(RecipeTag, RecipeTag.tag_id == Tag.id)
                .join(Recipe, Recipe.id == RecipeTag.recipe_id)
                .where(Recipe.status == "published", Recipe.deleted_at.is_(None))
                .group_by(Tag.name)
                .order_by(func.count(RecipeTag.recipe_id).desc(), Tag.name.asc())
                .limit(24)
            )
        ).all()

        stats = StatsResponse(
            dish_count=dish_count,
            recipe_count=recipe_count,
            cuisine_count=cuisine_count,
            ingredient_count=ingredient_count,
            game_level_count=game_level_count,
            mapped_dish_count=mapped_dish_count,
            tags=[{"name": row[0], "count": int(row[1])} for row in tag_rows],
        )
        await self.cache.set_json("stats:overview", stats.model_dump(mode="json"), ttl_seconds=120)
        return stats

    async def admin_review_recipe(
        self,
        *,
        recipe_id: uuid.UUID,
        payload: AdminReviewRequest,
        actor: User,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        recipe = (
            await self.db.execute(select(Recipe).where(Recipe.id == recipe_id))
        ).scalar_one_or_none()
        if recipe is None:
            raise AppError("RECIPE_NOT_FOUND", "未找到待审核菜谱", status_code=404)

        old_state = {
            "status": recipe.status,
            "published_rank": recipe.published_rank,
            "review_score": float(recipe.review_score),
        }

        review = RecipeReviewRun(
            recipe_id=recipe.id,
            dish_id=recipe.dish_id,
            reviewer_user_id=actor.id,
            reviewer_type="human",
            reviewer_name=actor.display_name,
            verdict=payload.verdict,
            scores={"overall": payload.review_score},
            rationale=payload.rationale,
        )
        self.db.add(review)

        recipe.review_score = Decimal(str(round(payload.review_score, 2)))
        if payload.verdict == "approve" and payload.publish:
            if payload.published_rank is None:
                raise AppError("RANK_REQUIRED", "正式发布必须指定 1~4 的排名", status_code=400)
            recipe.status = "published"
            recipe.published_rank = payload.published_rank
        elif payload.verdict == "reject":
            recipe.status = "archived"
            recipe.published_rank = None
        else:
            recipe.status = "reviewed"
            recipe.published_rank = None
        recipe.version += 1

        self.db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="recipe.review",
                entity_type="recipe",
                entity_id=str(recipe.id),
                diff_json={
                    "before": old_state,
                    "after": {
                        "status": recipe.status,
                        "published_rank": recipe.published_rank,
                        "review_score": float(recipe.review_score),
                    },
                },
                request_id=request_id,
            )
        )
        await self.db.commit()
        await self.invalidate_recipe_caches(recipe)
        return {
            "id": str(recipe.id),
            "slug": recipe.slug,
            "status": recipe.status,
            "published_rank": recipe.published_rank,
            "review_score": float(recipe.review_score),
        }

    async def admin_update_dish_geo(
        self,
        *,
        dish_id: uuid.UUID,
        payload: AdminDishGeoUpdate,
        actor: User,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        dish = (await self.db.execute(select(Dish).where(Dish.id == dish_id))).scalar_one_or_none()
        if dish is None:
            raise AppError("DISH_NOT_FOUND", "未找到菜品", status_code=404)

        dish.province = payload.province.strip()
        dish.city = payload.city.strip()
        dish.latitude = payload.latitude
        dish.longitude = payload.longitude
        dish.geo_precision = payload.geo_precision
        dish.geo_note = payload.geo_note.strip()
        dish.status = payload.status
        dish.version += 1

        self.db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="dish.geo_update",
                entity_type="dish",
                entity_id=str(dish.id),
                diff_json=payload.model_dump(),
                request_id=request_id,
            )
        )
        await self.db.commit()
        await self.cache.delete("map:regions", "stats:overview")
        return {
            "id": str(dish.id),
            "slug": dish.slug,
            "canonical_name": dish.canonical_name,
            "province": dish.province,
            "city": dish.city,
            "geo_precision": dish.geo_precision,
            "status": dish.status,
        }

    async def invalidate_recipe_caches(self, recipe: Recipe) -> None:
        keys = [
            f"recipe:detail:{recipe.id}",
            f"recipe:detail:{recipe.slug}",
            "map:regions",
            "stats:overview",
        ]
        if recipe.legacy_id:
            keys.append(f"recipe:detail:{recipe.legacy_id}")
        await self.cache.delete(*keys)

    async def _is_favorited(self, user_id: uuid.UUID, recipe_id: uuid.UUID) -> bool:
        res = await self.db.execute(
            select(UserFavorite.id).where(
                UserFavorite.user_id == user_id, UserFavorite.recipe_id == recipe_id
            )
        )
        return res.scalar_one_or_none() is not None

    async def _load_media_urls(self, media_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not media_ids:
            return {}
        rows = (
            await self.db.execute(
                select(MediaAsset.id, MediaAsset.public_url).where(MediaAsset.id.in_(media_ids))
            )
        ).all()
        return {row[0]: row[1] for row in rows}

    def _to_card(self, recipe: Recipe, media_map: dict[uuid.UUID, str]) -> RecipeCardOut:
        return RecipeCardOut(
            id=recipe.id,
            dish_id=recipe.dish_id,
            slug=recipe.slug,
            dish_slug=recipe.dish.slug,
            dish_name=recipe.dish.canonical_name,
            name=recipe.name,
            summary=recipe.summary,
            cuisine=recipe.cuisine,
            difficulty=recipe.difficulty,
            time_minutes=recipe.time_minutes,
            servings=recipe.servings,
            icon=recipe.icon,
            variant_key=recipe.variant_key,
            variant_name=recipe.variant_name,
            published_rank=recipe.published_rank,
            review_score=float(recipe.review_score or 0),
            tags=[link.tag.name for link in recipe.tag_links if link.tag is not None],
            aliases=[link.alias for link in recipe.alias_links],
            cover_url=media_map.get(recipe.cover_media_id) if recipe.cover_media_id else None,
            location=_build_location(recipe.dish),
        )
