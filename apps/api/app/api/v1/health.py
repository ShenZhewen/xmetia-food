from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.db.session import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
async def liveness(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "ai": {
            "provider": "deepseek",
            "configured": settings.deepseek_configured,
            "model": settings.deepseek_model,
        },
    }


@router.get("/ready")
async def readiness(
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    db_ok = False
    try:
        res = await db.execute(text("SELECT 1"))
        db_ok = res.scalar_one() == 1
    except Exception:
        db_ok = False

    redis_ok = await cache.ping()
    return {
        "status": "ready" if db_ok else "degraded",
        "database": {"status": "connected" if db_ok else "error"},
        "redis": {
            "status": (
                "connected"
                if redis_ok
                else ("fallback" if settings.redis_url else "memory")
            )
        },
        "media": {"driver": settings.media_storage_driver},
    }
