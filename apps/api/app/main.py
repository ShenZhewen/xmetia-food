from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1 import admin, auth, chat, game, health, me, recipes
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers, request_id_ctx
from app.core.logging import configure_logging
from app.core.redis_client import init_cache_service
from app.db.session import close_engine, init_engine

logger = logging.getLogger("xmetai.http")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_engine(cfg)
        cache = init_cache_service(cfg)
        await cache.connect()
        try:
            yield
        finally:
            await cache.close()
            await close_engine()

    app = FastAPI(
        title="灶见 · xmetai-food API",
        version=cfg.app_version,
        description="灶见 v2 模块化单体后端 API（OpenAPI 3.1）",
        lifespan=lifespan,
    )

    # Strict CORS whitelist (no wildcard '*')
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:16]}"
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.info("%s %s (%sms)", request.method, request.url.path, duration_ms)
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    register_exception_handlers(app)

    v1 = APIRouter(prefix="/api/v1")
    v1.include_router(health.router)
    v1.include_router(auth.router)
    v1.include_router(recipes.router)
    v1.include_router(chat.router)
    v1.include_router(me.router)
    v1.include_router(game.router)
    v1.include_router(admin.router)
    app.include_router(v1)

    if cfg.media_storage_driver == "local":
        media_root = Path(cfg.media_local_root)
        media_root.mkdir(parents=True, exist_ok=True)
        app.mount("/media", StaticFiles(directory=str(media_root)), name="media")

    return app


app = create_app()
