from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import exists, func, select

from app.core.config import get_settings
from app.core.redis_client import init_cache_service
from app.db.session import get_session_factory, init_engine
from app.models.ingestion import IngestionJob, RecipeReviewRun
from app.models.recipe import Recipe
from app.services.crawler_service import CrawlerService
from app.services.qa_service import REVIEWER_NAME, AiQaService
from app.services.scheduler_service import MultiDomainCrawlScheduler

logger = logging.getLogger("xmetai.worker")


async def on_startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    init_engine(settings)
    cache = init_cache_service(settings)
    await cache.connect()
    ctx["cache"] = cache


async def on_shutdown(ctx: dict[str, Any]) -> None:
    cache = ctx.get("cache")
    if cache is not None:
        await cache.close()


async def run_ingestion_job(ctx: dict[str, Any], job_id: str) -> dict[str, Any]:
    """Unified background worker task: web crawl (+ auto DeepSeek QA), local import, or AI QA."""
    factory = get_session_factory()
    cache = ctx.get("cache") or init_cache_service()

    async with factory() as db:
        job = (
            await db.execute(select(IngestionJob).where(IngestionJob.id == uuid.UUID(job_id)))
        ).scalar_one_or_none()
        if job is None:
            return {"status": "missing"}

        job.status = "running"
        job.attempts += 1
        job.started_at = datetime.now(timezone.utc)
        await db.commit()

        try:
            if job.job_type == "local_import":
                summary = _scan_local_archive(job.target)
            elif job.job_type == "recipe_crawl":
                crawler = CrawlerService(db, cache)
                crawl_res = await crawler.crawl_recipe_url(job.target, job_id=job.id)
                summary = {"crawl": crawl_res}
                # Auto-chain DeepSeek AI QA right after inserting a new candidate recipe
                if crawl_res.get("status") == "inserted" and get_settings().deepseek_configured:
                    qa = AiQaService(db, cache)
                    qa_res = await qa.inspect_recipe(uuid.UUID(crawl_res["recipe_id"]))
                    summary["ai_qa"] = qa_res
            elif job.job_type == "ai_review":
                qa = AiQaService(db, cache)
                summary = await qa.inspect_recipe(uuid.UUID(job.target))
            else:
                summary = {"mode": job.job_type, "target": job.target, "processed": True}

            job.status = "succeeded"
            job.result_summary = summary
            job.finished_at = datetime.now(timezone.utc)
            await db.commit()
            return summary
        except Exception as exc:
            logger.exception("Ingestion job %s failed: %s", job_id, exc)
            job.status = "failed"
            job.error = str(exc)[:1000]
            job.finished_at = datetime.now(timezone.utc)
            await db.commit()
            return {"status": "failed", "error": str(exc)}


async def auto_qa_reviewed_batch(ctx: dict[str, Any]) -> dict[str, Any]:
    """Scheduled cron: inspect unreviewed candidate recipes with DeepSeek (FOR UPDATE SKIP LOCKED)."""
    settings = get_settings()
    if not settings.deepseek_configured:
        return {"skipped": "deepseek_not_configured"}

    factory = get_session_factory()
    cache = ctx.get("cache") or init_cache_service(settings)
    processed: list[dict[str, Any]] = []

    async with factory() as db:
        pub_count = int(
            (
                await db.execute(
                    select(func.count(Recipe.id)).where(
                        Recipe.status == "published",
                        Recipe.deleted_at.is_(None),
                    )
                )
            ).scalar_one()
        )
        if pub_count >= settings.auto_qa_max_published:
            return {"skipped": "qa_cap_reached", "published": pub_count, "cap": settings.auto_qa_max_published}

        reviewed_subq = exists().where(
            RecipeReviewRun.recipe_id == Recipe.id,
            RecipeReviewRun.reviewer_name == REVIEWER_NAME,
        )
        stmt = (
            select(Recipe.id)
            .where(
                Recipe.status == "reviewed",
                Recipe.deleted_at.is_(None),
                ~reviewed_subq,
            )
            .order_by(Recipe.created_at.desc())
            .limit(5)
            .with_for_update(skip_locked=True)
        )
        recipe_ids = list((await db.execute(stmt)).scalars().all())
        qa = AiQaService(db, cache, settings)
        for rid in recipe_ids:
            try:
                res = await qa.inspect_recipe(rid)
                processed.append(res)
            except Exception as exc:
                # Transient DeepSeek failure: do NOT insert permanent rejection so next cron retries
                logger.warning("Transient AI QA failure for %s (will retry): %s", rid, exc)

    return {"processed_count": len(processed), "results": processed}


def _scan_local_archive(target_dir: str) -> dict[str, Any]:
    """Read-only scan of a local recipe archive directory to inventory candidate recipes."""
    path = Path(target_dir)
    if not path.exists() or not path.is_dir():
        raise FileNotFoundError(f"本地目录不存在: {target_dir}")
    extensions = {".txt", ".md", ".docx", ".pdf", ".json", ".mp4"}
    counts: dict[str, int] = {}
    sample_files: list[str] = []
    for item in path.rglob("*"):
        if item.is_file() and item.suffix.lower() in extensions:
            ext = item.suffix.lower()
            counts[ext] = counts.get(ext, 0) + 1
            if len(sample_files) < 20:
                sample_files.append(item.name)
    return {
        "directory": str(path),
        "total_files": sum(counts.values()),
        "by_extension": counts,
        "sample_files": sample_files,
    }


async def multi_domain_crawl_tick(ctx: dict[str, Any]) -> dict[str, Any]:
    """Run one non-blocking round across all ready (non-cooling) recipe sources concurrently."""
    settings = get_settings()
    factory = get_session_factory()
    cache = ctx.get("cache") or init_cache_service(settings)
    scheduler = MultiDomainCrawlScheduler(factory, cache, settings)
    results = await scheduler.run_concurrent_round()
    return {"dispatched": len(results), "results": results}


def _redis_settings() -> RedisSettings:
    settings = get_settings()
    if settings.redis_url:
        return RedisSettings.from_dsn(settings.redis_url)
    return RedisSettings(host="127.0.0.1", port=6379, database=0)


class WorkerSettings:
    functions = [run_ingestion_job, multi_domain_crawl_tick]
    cron_jobs = [
        cron(auto_qa_reviewed_batch, minute={0, 10, 20, 30, 40, 50}),
    ]
    on_startup = on_startup
    on_shutdown = on_shutdown
    redis_settings = _redis_settings()
    max_jobs = 8
    job_timeout = 300
