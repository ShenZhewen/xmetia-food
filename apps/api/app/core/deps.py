from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.auth import User


def _extract_access_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.removeprefix("Bearer ").strip()
    return request.cookies.get("xmetai_access_token")


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    token = _extract_access_token(request)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        return None
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError:
        return None
    result = await db.execute(
        select(User).where(User.id == user_id, User.status == "active", User.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise AppError("UNAUTHORIZED", "请先登录后再执行此操作", status_code=401)
    return user


def require_roles(*allowed_roles: str) -> Callable:
    async def _guard(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise AppError("FORBIDDEN", "当前账号没有执行该操作的权限", status_code=403)
        return user

    return _guard


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def rate_limit(
    scope: str,
    guest_limit: int,
    user_limit: int,
    window_seconds: int,
) -> Callable:
    async def _limiter(
        request: Request,
        user: User | None = Depends(get_optional_user),
        cache: CacheAndRateLimitService = Depends(get_cache_service),
    ) -> None:
        if user is not None:
            bucket = f"{scope}:u:{user.id}"
            limit = user_limit
        else:
            bucket = f"{scope}:ip:{client_ip(request)}"
            limit = guest_limit
        allowed, _remaining = await cache.check_rate_limit(bucket, limit, window_seconds)
        if not allowed:
            raise AppError(
                "RATE_LIMIT_EXCEEDED",
                "请求过于频繁，请稍后再试",
                status_code=429,
                details={"scope": scope, "window_seconds": window_seconds},
            )

    return _limiter
