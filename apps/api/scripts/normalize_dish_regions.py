"""One-off normalization of Dish.province / Dish.city into canonical provinces & cities.

Usage:
    python scripts/normalize_dish_regions.py [--dry-run]
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.config import get_settings
from app.core.redis_client import CacheAndRateLimitService
from app.db.session import close_engine, get_session_factory, init_engine
from app.models.recipe import Dish
from app.services.region_catalog import normalize_region


async def run(*, dry_run: bool = False) -> None:
    settings = get_settings()
    init_engine(settings)
    factory = get_session_factory()
    updated = 0
    total = 0
    try:
        async with factory() as db:
            dishes = (
                await db.execute(
                    select(Dish).where(
                        Dish.deleted_at.is_(None),
                        Dish.latitude.is_not(None),
                        Dish.longitude.is_not(None),
                    )
                )
            ).scalars().all()
            total = len(dishes)
            for dish in dishes:
                norm = normalize_region(
                    dish.province,
                    dish.city,
                    float(dish.latitude) if dish.latitude is not None else None,
                    float(dish.longitude) if dish.longitude is not None else None,
                )
                new_prov = norm.province[:64]
                new_city = norm.city[:64]
                new_note = dish.geo_note or ""
                if norm.cultural_region and norm.cultural_region not in new_note:
                    new_note = (
                        f"{norm.cultural_region}风味 · {new_note}"
                        if new_note
                        else f"{norm.cultural_region}风味"
                    )[:300]

                if (
                    dish.province != new_prov
                    or dish.city != new_city
                    or (new_note and dish.geo_note != new_note)
                ):
                    updated += 1
                    if not dry_run:
                        dish.province = new_prov
                        dish.city = new_city
                        dish.geo_note = new_note
            if not dry_run:
                await db.commit()

        if not dry_run:
            cache = CacheAndRateLimitService(settings.redis_url)
            await cache.connect()
            await cache.delete("map:regions")
            await cache.close()
    finally:
        await close_engine()

    print(f"Scanned {total} dishes, {'would update' if dry_run else 'updated'} {updated} rows.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(dry_run=args.dry_run))
