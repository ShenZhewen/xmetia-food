from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.ingestion import IngestionJob

logger = logging.getLogger("xmetai.worker")


async def run_ingestion_job(ctx: dict[str, Any], job_id: str) -> dict[str, Any]:
    """Unified background worker task for web crawling, local archive import, and AI review."""
    factory = get_session_factory()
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
            elif job.job_type in ("recipe_crawl", "sitemap_crawl"):
                summary = {
                    "mode": job.job_type,
                    "target": job.target,
                    "note": "Queued for polite robots-aware crawl pipeline",
                }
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


def _redis_settings() -> RedisSettings:
    settings = get_settings()
    if settings.redis_url:
        return RedisSettings.from_dsn(settings.redis_url)
    return RedisSettings(host="127.0.0.1", port=6379, database=0)


class WorkerSettings:
    functions = [run_ingestion_job]
    redis_settings = _redis_settings()
    max_jobs = 8
    job_timeout = 300
