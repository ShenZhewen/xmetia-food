"""24/7 Continuous Multi-Domain Crawler + DeepSeek AI QA & Auto-Publish Daemon.

Managed by systemd (`xmetai-food-v2-crawler.service`). Handles SIGTERM/SIGINT cleanly.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.redis_client import init_cache_service
from app.db.session import close_engine, get_session_factory, init_engine
from app.models.recipe import Recipe
from app.services.qa_service import AiQaService
from app.services.scheduler_service import MultiDomainCrawlScheduler

logger = logging.getLogger("xmetai.daemon")


async def _qa_and_publish(
    factory,
    cache,
    settings,
    recipe_id: str,
    sem: asyncio.Semaphore,
) -> None:
    async with sem:
        try:
            async with factory() as db:
                qa = AiQaService(db, cache, settings)
                res = await qa.inspect_recipe(uuid.UUID(recipe_id), apply_changes=True)
                if res.get("passed") and res.get("verdict") == "approve":
                    rec = (
                        await db.execute(
                            select(Recipe)
                            .where(Recipe.id == uuid.UUID(recipe_id))
                            .options(selectinload(Recipe.dish))
                        )
                    ).scalar_one_or_none()
                    if rec and rec.cover_media_id and rec.dish:
                        used_ranks = {
                            r[0]
                            for r in (
                                await db.execute(
                                    select(Recipe.published_rank).where(
                                        Recipe.dish_id == rec.dish_id,
                                        Recipe.status == "published",
                                        Recipe.published_rank.is_not(None),
                                    )
                                )
                            ).all()
                        }
                        next_rank = next((rk for rk in (1, 2, 3, 4) if rk not in used_ranks), None)
                        if next_rank is None:
                            logger.info("[QA_FULL_SLOTS] %s (all 4 ranks occupied, kept in reviewed)", rec.name)
                            return
                        if rec.dish.geo_precision == "pending" or not rec.dish.province:
                            rec.dish.province = "江南"
                            rec.dish.city = "江浙风味"
                            rec.dish.latitude = 30.2741
                            rec.dish.longitude = 120.1551
                            rec.dish.geo_precision = "province"
                            rec.dish.geo_note = "经典风味菜品"
                        rec.dish.status = "published"
                        rec.status = "published"
                        rec.published_rank = next_rank
                        await db.commit()
                        await cache.delete(
                            f"recipe:detail:{rec.slug}",
                            f"recipe:detail:{rec.id}",
                            "stats:overview",
                            "map:regions",
                        )
                        logger.info(
                            "[PUBLISHED] %s | %s | rank=%s | score=%s | %s·%s | /recipes/%s",
                            rec.name,
                            rec.cuisine,
                            next_rank,
                            rec.review_score,
                            rec.dish.province,
                            rec.dish.city,
                            rec.slug,
                        )
                else:
                    logger.info(
                        "[QA_HOLD] %s -> %s",
                        res.get("name"),
                        res.get("issues") or res.get("verdict"),
                    )
        except Exception as exc:
            logger.warning("[QA_ERR] %s: %s", recipe_id, exc)


async def run_forever() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_engine(settings)
    cache = init_cache_service(settings)
    await cache.connect()
    factory = get_session_factory()
    scheduler = MultiDomainCrawlScheduler(factory, cache, settings)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    qa_sem = asyncio.Semaphore(4)
    qa_tasks: set[asyncio.Task] = set()
    qa_cap = settings.auto_qa_max_published
    qa_paused_logged = False
    logger.info(
        "24/7 Multi-domain crawler daemon started (%d sources, auto_qa_max_published=%d)",
        len(scheduler.sources),
        qa_cap,
    )

    try:
        while not stop_event.is_set():
            try:
                # Check if published recipes already reached the auto-QA cap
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
                qa_enabled = pub_count < qa_cap
                if not qa_enabled and not qa_paused_logged:
                    logger.info(
                        "[QA_PAUSED_AT_CAP] Published recipes reached %d/%d — stopping DeepSeek QA (0 token mode), continuing free crawling into reviewed pool!",
                        pub_count,
                        qa_cap,
                    )
                    qa_paused_logged = True

                results = await scheduler.run_concurrent_round()
                for item in results:
                    if item.get("status") == "inserted":
                        logger.info(
                            "[CRAWLED] [%s] %s (cover=%s, step_imgs=%s, qa=%s)",
                            item.get("source"),
                            item.get("name"),
                            item.get("has_cover_image"),
                            item.get("step_images_saved"),
                            "on" if qa_enabled else "off(crawl-only)",
                        )
                        if qa_enabled:
                            task = asyncio.create_task(
                                _qa_and_publish(factory, cache, settings, item["recipe_id"], qa_sem)
                            )
                            qa_tasks.add(task)
                            task.add_done_callback(qa_tasks.discard)
            except Exception as exc:
                logger.exception("Crawl round error: %s", exc)

            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop_event.wait(), timeout=2.5)
    finally:
        if qa_tasks:
            logger.info("Draining %d in-flight QA tasks before exit...", len(qa_tasks))
            await asyncio.gather(*qa_tasks, return_exceptions=True)
        await cache.close()
        await close_engine()
        logger.info("24/7 crawler daemon stopped cleanly.")


if __name__ == "__main__":
    asyncio.run(run_forever())
