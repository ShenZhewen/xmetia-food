from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.deps import require_roles
from app.core.errors import AppError, request_id_ctx
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.db.session import get_db
from app.models.auth import User
from app.models.ingestion import IngestionJob, RecipeReviewRun
from app.models.media import MediaAsset
from app.models.recipe import Dish, Recipe, RecipeTag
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
    q: str = Query(default="", max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    _actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    stmt = select(Recipe).where(Recipe.deleted_at.is_(None))
    count_stmt = select(func.count(Recipe.id)).where(Recipe.deleted_at.is_(None))
    if status:
        stmt = stmt.where(Recipe.status == status)
        count_stmt = count_stmt.where(Recipe.status == status)
    if q.strip():
        pat = f"%{q.strip()}%"
        cond = or_(Recipe.name.ilike(pat), Recipe.slug.ilike(pat), Recipe.cuisine.ilike(pat))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int((await db.execute(count_stmt)).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(Recipe.updated_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    status_counts_rows = (
        await db.execute(
            select(Recipe.status, func.count(Recipe.id))
            .where(Recipe.deleted_at.is_(None))
            .group_by(Recipe.status)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in status_counts_rows}

    items = [
        {
            "id": str(r.id),
            "dish_id": str(r.dish_id),
            "slug": r.slug,
            "name": r.name,
            "cuisine": r.cuisine,
            "variant_name": r.variant_name,
            "status": r.status,
            "published_rank": r.published_rank,
            "review_score": float(r.review_score or 0),
            "quality_score": float(r.quality_score or 0),
            "has_cover": r.cover_media_id is not None,
            "source_code": r.source_code,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_more": (page * page_size) < total,
        "counts": counts,
    }


@router.get("/recipes/{recipe_id}")
async def admin_get_recipe_detail(
    recipe_id: uuid.UUID,
    _actor: User = editor_guard,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Inspect full recipe content regardless of status (draft/reviewed/published/archived)."""
    rec = (
        await db.execute(
            select(Recipe)
            .where(Recipe.id == recipe_id, Recipe.deleted_at.is_(None))
            .options(
                selectinload(Recipe.dish),
                selectinload(Recipe.ingredients),
                selectinload(Recipe.steps),
                selectinload(Recipe.tag_links).selectinload(RecipeTag.tag),
            )
        )
    ).scalar_one_or_none()
    if rec is None:
        raise AppError("RECIPE_NOT_FOUND", "未找到该菜谱", status_code=404)

    media_ids = [m for m in [rec.cover_media_id, *(s.media_id for s in rec.steps)] if m]
    media_map: dict[uuid.UUID, str] = {}
    if media_ids:
        m_rows = (
            await db.execute(
                select(MediaAsset.id, MediaAsset.public_url).where(MediaAsset.id.in_(media_ids))
            )
        ).all()
        media_map = {row[0]: row[1] for row in m_rows}

    reviews = (
        await db.execute(
            select(RecipeReviewRun)
            .where(RecipeReviewRun.recipe_id == rec.id)
            .order_by(RecipeReviewRun.created_at.desc())
            .limit(5)
        )
    ).scalars().all()

    return {
        "id": str(rec.id),
        "dish_id": str(rec.dish_id),
        "slug": rec.slug,
        "name": rec.name,
        "summary": rec.summary,
        "cuisine": rec.cuisine,
        "difficulty": rec.difficulty,
        "time_minutes": rec.time_minutes,
        "servings": rec.servings,
        "variant_name": rec.variant_name,
        "status": rec.status,
        "published_rank": rec.published_rank,
        "review_score": float(rec.review_score or 0),
        "source_code": rec.source_code,
        "reference_url": rec.reference_url,
        "cover_url": media_map.get(rec.cover_media_id) if rec.cover_media_id else None,
        "tags": [lk.tag.name for lk in rec.tag_links if lk.tag is not None],
        "tips": list(rec.tips or []),
        "location": (
            {
                "province": rec.dish.province,
                "city": rec.dish.city,
                "precision": rec.dish.geo_precision,
                "note": rec.dish.geo_note,
            }
            if rec.dish
            else None
        ),
        "ingredients": [
            {
                "name": i.raw_name,
                "amount": i.amount_text,
                "note": i.note,
                "section": i.section,
            }
            for i in sorted(rec.ingredients, key=lambda x: (x.section, x.position))
        ],
        "steps": [
            {
                "position": s.position,
                "instruction": s.instruction,
                "duration_seconds": s.duration_seconds,
                "heat_level": s.heat_level,
                "safety_note": s.safety_note,
                "media_url": media_map.get(s.media_id) if s.media_id else None,
            }
            for s in sorted(rec.steps, key=lambda x: x.position)
        ],
        "reviews": [
            {
                "id": rv.id,
                "reviewer_type": rv.reviewer_type,
                "reviewer_name": rv.reviewer_name,
                "reviewer_model": rv.reviewer_model,
                "verdict": rv.verdict,
                "scores": rv.scores,
                "rationale": rv.rationale,
                "created_at": rv.created_at.isoformat(),
            }
            for rv in reviews
        ],
    }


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
