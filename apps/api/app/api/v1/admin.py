from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import require_roles
from app.core.errors import request_id_ctx
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.db.session import get_db
from app.models.auth import User
from app.models.ingestion import IngestionJob
from app.models.recipe import Dish, Recipe
from app.schemas.recipe import AdminDishGeoUpdate, AdminReviewRequest
from app.services.media_service import MediaService
from app.services.qa_service import AiQaService
from app.services.recipe_service import RecipeService

router = APIRouter(prefix="/admin", tags=["admin"])
editor_guard = Depends(require_roles("editor", "admin"))


class IngestionJobCreateRequest(BaseModel):
    job_type: str = Field(pattern="^(recipe_crawl|sitemap_crawl|local_import|ai_review|embedding)$")
    target: str = Field(min_length=1, max_length=1000)
    priority: int = Field(default=0, ge=-10, le=10)
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/recipes")
async def admin_list_recipes(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    stmt = select(Recipe).order_by(Recipe.updated_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(Recipe.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    items = [
        {
            "id": str(r.id),
            "dish_id": str(r.dish_id),
            "slug": r.slug,
            "name": r.name,
            "variant_name": r.variant_name,
            "status": r.status,
            "published_rank": r.published_rank,
            "review_score": float(r.review_score or 0),
            "quality_score": float(r.quality_score or 0),
            "source_code": r.source_code,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return {"items": items, "total": len(items)}


@router.post("/recipes/{recipe_id}/review")
async def admin_review_recipe(
    recipe_id: uuid.UUID,
    payload: AdminReviewRequest,
    actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> dict[str, Any]:
    service = RecipeService(db, cache)
    return await service.admin_review_recipe(
        recipe_id=recipe_id,
        payload=payload,
        actor=actor,
        request_id=request_id_ctx.get(),
    )


@router.post("/recipes/{recipe_id}/ai-qa")
async def admin_ai_qa_recipe(
    recipe_id: uuid.UUID,
    apply_changes: bool = Query(default=True),
    _actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> dict[str, Any]:
    qa = AiQaService(db, cache)
    return await qa.inspect_recipe(recipe_id, apply_changes=apply_changes)


@router.get("/dishes")
async def admin_list_dishes(
    geo_precision: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    stmt = select(Dish).order_by(Dish.updated_at.desc()).limit(limit)
    if geo_precision:
        stmt = stmt.where(Dish.geo_precision == geo_precision)
    rows = (await db.execute(stmt)).scalars().all()
    items = [
        {
            "id": str(d.id),
            "slug": d.slug,
            "canonical_name": d.canonical_name,
            "cuisine": d.cuisine,
            "province": d.province,
            "city": d.city,
            "latitude": d.latitude,
            "longitude": d.longitude,
            "geo_precision": d.geo_precision,
            "geo_note": d.geo_note,
            "status": d.status,
        }
        for d in rows
    ]
    return {"items": items, "total": len(items)}


@router.put("/dishes/{dish_id}/geo")
async def admin_update_dish_geo(
    dish_id: uuid.UUID,
    payload: AdminDishGeoUpdate,
    actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> dict[str, Any]:
    service = RecipeService(db, cache)
    return await service.admin_update_dish_geo(
        dish_id=dish_id,
        payload=payload,
        actor=actor,
        request_id=request_id_ctx.get(),
    )


@router.get("/ingestion/jobs")
async def admin_list_jobs(
    limit: int = Query(default=30, ge=1, le=100),
    _actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    rows = (
        await db.execute(select(IngestionJob).order_by(IngestionJob.created_at.desc()).limit(limit))
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(j.id),
                "job_type": j.job_type,
                "target": j.target,
                "status": j.status,
                "attempts": j.attempts,
                "result_summary": j.result_summary,
                "error": j.error,
                "created_at": j.created_at.isoformat(),
            }
            for j in rows
        ],
        "total": len(rows),
    }


@router.post("/ingestion/jobs", status_code=201)
async def admin_create_job(
    payload: IngestionJobCreateRequest,
    actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    job = IngestionJob(
        job_type=payload.job_type,
        target=payload.target,
        priority=payload.priority,
        payload=payload.payload,
        status="queued",
        triggered_by=actor.id,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    enqueued = False
    settings = get_settings()
    if settings.redis_url:
        try:
            from arq import create_pool
            from arq.connections import RedisSettings

            pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            await pool.enqueue_job("run_ingestion_job", str(job.id))
            await pool.aclose()
            enqueued = True
        except Exception:
            enqueued = False

    return {
        "id": str(job.id),
        "status": job.status,
        "job_type": job.job_type,
        "enqueued": enqueued,
    }


@router.post("/media/upload", status_code=201)
async def admin_upload_media(
    file: UploadFile = File(...),
    actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    data = await file.read()
    service = MediaService(db)
    asset = await service.store_upload(
        filename=file.filename or "upload.bin",
        content_type=file.content_type or "application/octet-stream",
        data=data,
        uploaded_by=actor.id,
    )
    return {
        "id": str(asset.id),
        "public_url": asset.public_url,
        "media_type": asset.media_type,
        "byte_size": asset.byte_size,
    }
