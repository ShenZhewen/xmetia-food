from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_user
from app.core.errors import AppError
from app.db.session import get_db
from app.models.auth import User
from app.models.recipe import Recipe
from app.models.user_features import GameLevel, GameRun, UserGameBest
from app.schemas.user_features import (
    GameLevelOut,
    GameRunSubmitRequest,
    LeaderboardEntryOut,
)

router = APIRouter(prefix="/game", tags=["game"])


@router.get("/levels", response_model=list[GameLevelOut])
async def list_game_levels(
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> list[GameLevelOut]:
    rows = (
        await db.execute(
            select(GameLevel, Recipe.slug)
            .join(Recipe, Recipe.id == GameLevel.recipe_id)
            .where(GameLevel.status == "published", Recipe.status == "published")
            .order_by(GameLevel.sort_order.asc(), GameLevel.title.asc())
        )
    ).all()

    best_map: dict[uuid.UUID, UserGameBest] = {}
    if user is not None:
        bests = (
            await db.execute(
                select(UserGameBest).where(
                    UserGameBest.user_id == user.id, UserGameBest.mode == "normal"
                )
            )
        ).scalars().all()
        best_map = {b.level_id: b for b in bests}

    return [
        GameLevelOut(
            id=lvl.id,
            level_key=lvl.level_key,
            recipe_id=lvl.recipe_id,
            recipe_slug=recipe_slug,
            level_version=lvl.level_version,
            title=lvl.title,
            subtitle=lvl.subtitle,
            difficulty=lvl.difficulty,
            estimated_seconds=lvl.estimated_seconds,
            sort_order=lvl.sort_order,
            config=lvl.config,
            reviewed_by=lvl.reviewed_by,
            review_notes=lvl.review_notes,
            user_best_score=best_map[lvl.id].best_score if lvl.id in best_map else None,
            user_best_stars=best_map[lvl.id].best_stars if lvl.id in best_map else None,
        )
        for lvl, recipe_slug in rows
    ]


@router.post("/runs", status_code=201)
async def submit_game_run(
    payload: GameRunSubmitRequest,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    level = (
        await db.execute(
            select(GameLevel).where(GameLevel.id == payload.level_id, GameLevel.status == "published")
        )
    ).scalar_one_or_none()
    if level is None:
        raise AppError("LEVEL_NOT_FOUND", "关卡不存在或未发布", status_code=404)

    run = GameRun(
        level_id=level.id,
        user_id=user.id if user else None,
        guest_session=payload.guest_session if user is None else None,
        mode=payload.mode,
        score=payload.score,
        stars=payload.stars,
        mistakes_count=payload.mistakes_count,
        elapsed_ms=payload.elapsed_ms,
        stage_breakdown=payload.stage_breakdown,
    )
    db.add(run)

    is_new_best = False
    if user is not None:
        best = (
            await db.execute(
                select(UserGameBest).where(
                    UserGameBest.user_id == user.id,
                    UserGameBest.level_id == level.id,
                    UserGameBest.mode == payload.mode,
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if best is None:
            db.add(
                UserGameBest(
                    user_id=user.id,
                    level_id=level.id,
                    mode=payload.mode,
                    best_score=payload.score,
                    best_stars=payload.stars,
                    best_elapsed_ms=payload.elapsed_ms,
                    attempts=1,
                    updated_at=now,
                )
            )
            is_new_best = True
        else:
            best.attempts += 1
            if payload.score > best.best_score or (
                payload.score == best.best_score and payload.elapsed_ms < best.best_elapsed_ms
            ):
                best.best_score = payload.score
                best.best_stars = max(best.best_stars, payload.stars)
                best.best_elapsed_ms = payload.elapsed_ms
                best.updated_at = now
                is_new_best = True

    await db.commit()
    return {
        "run_id": str(run.id),
        "saved_to_cloud": user is not None,
        "is_new_best": is_new_best,
    }


@router.get("/levels/{level_id}/leaderboard", response_model=list[LeaderboardEntryOut])
async def level_leaderboard(
    level_id: uuid.UUID,
    mode: str = Query(default="normal", pattern="^(normal|challenge)$"),
    limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[LeaderboardEntryOut]:
    rows = (
        await db.execute(
            select(UserGameBest, User.display_name)
            .join(User, User.id == UserGameBest.user_id)
            .where(UserGameBest.level_id == level_id, UserGameBest.mode == mode)
            .order_by(
                UserGameBest.best_score.desc(),
                UserGameBest.best_elapsed_ms.asc(),
            )
            .limit(limit)
        )
    ).all()
    return [
        LeaderboardEntryOut(
            rank=idx + 1,
            display_name=name,
            best_score=best.best_score,
            best_stars=best.best_stars,
            best_elapsed_ms=best.best_elapsed_ms,
            attempts=best.attempts,
            updated_at=best.updated_at,
        )
        for idx, (best, name) in enumerate(rows)
    ]
