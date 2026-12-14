from __future__ import annotations

import argparse
import json
from pathlib import Path

from config import Settings
from postgres_store import Database
from recipe_crawler import RecipeCrawler
from recipe_repository import PostgresRecipeWriter
from redis_support import RedisService


def main() -> None:
    parser = argparse.ArgumentParser(description="采集并规范化公开菜谱")
    parser.add_argument("--source", default="douguo")
    parser.add_argument(
        "--sitemap",
        default="https://www.douguo.com/sitemap/pc/sitemap-book1.xml.gz",
    )
    parser.add_argument("--urls-file")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--max-attempts", type=int, default=90)
    parser.add_argument("--min-quality", type=float, default=70)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    if not settings.database_url:
        raise SystemExit("DATABASE_URL 未配置")

    database = Database(settings.database_url)
    writer = PostgresRecipeWriter(database)
    redis_service = None
    if settings.redis_url:
        redis_service = RedisService(settings.redis_url)
        redis_service.ping()

    crawler = RecipeCrawler(writer, settings, redis_service)
    if args.urls_file:
        urls = [
            line.strip()
            for line in Path(args.urls_file).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    else:
        urls = crawler.sitemap_urls(args.sitemap)
    recipe_urls = [
        url
        for url in urls
        if "/cookbook/" in url and url.endswith(".html")
    ]
    recipe_urls = list(dict.fromkeys(recipe_urls))[: args.max_attempts]
    print(
        json.dumps(
            {
                "source": args.source,
                "sitemap_urls": len(urls),
                "recipe_urls": len(recipe_urls),
                "target_successes": args.limit,
                "redis_queue": redis_service is not None,
                "dry_run": args.dry_run,
            },
            ensure_ascii=False,
        )
    )
    if args.dry_run:
        print("\n".join(recipe_urls[:10]))
        return

    if redis_service:
        redis_service.enqueue_urls(recipe_urls)

    successes = 0
    failures = 0
    queue_index = 0
    while successes < args.limit and queue_index < len(recipe_urls):
        if redis_service:
            url = redis_service.pop_url(timeout_seconds=1)
            queue_index += 1
        else:
            url = recipe_urls[queue_index]
            queue_index += 1
        if not url:
            continue
        result = crawler.crawl_one(
            source_code=args.source,
            url=url,
            min_quality_score=args.min_quality,
        )
        if result["status"] == "inserted":
            successes += 1
        else:
            failures += 1
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if result["status"] == "throttled":
            print(
                json.dumps(
                    {
                        "circuit_breaker": "stopped",
                        "message": "来源暂时限流，待恢复后降低并发并重新运行",
                    },
                    ensure_ascii=False,
                )
            )
            break

    summary = {
        "inserted": successes,
        "not_inserted": failures,
        "attempted": queue_index,
    }
    print(json.dumps({"summary": summary}, ensure_ascii=False))
    if successes == 0:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
