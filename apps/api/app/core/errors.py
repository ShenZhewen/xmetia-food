from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
logger = logging.getLogger("xmetai.errors")


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def error_payload(
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id_ctx.get(),
            "details": details or {},
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_errors = []
        first_msg = "请求参数校验失败"
        for err in exc.errors():
            item = dict(err)
            if isinstance(item.get("ctx"), dict):
                item["ctx"] = {k: str(v) for k, v in item["ctx"].items()}
            safe_errors.append(item)
        if safe_errors and isinstance(safe_errors[0].get("msg"), str):
            raw_msg = safe_errors[0]["msg"]
            if raw_msg.startswith("Value error, "):
                first_msg = raw_msg.removeprefix("Value error, ")
        return JSONResponse(
            status_code=422,
            content=error_payload(
                "VALIDATION_ERROR",
                first_msg,
                {"errors": safe_errors},
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                f"HTTP_{exc.status_code}",
                str(exc.detail) if exc.detail else "请求失败",
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content=error_payload("INTERNAL_ERROR", "服务暂时不可用，请稍后重试"),
        )
