from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_user, rate_limit
from app.core.redis_client import CacheAndRateLimitService, get_cache_service
from app.db.session import get_db
from app.models.auth import User
from app.models.chat import ChatMessage, ChatSession
from app.schemas.chat import ChatMessageOut, ChatSessionOut, ChatStreamRequest
from app.services.ai_service import AiChatService

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post(
    "/stream",
    dependencies=[Depends(rate_limit("ai_chat", guest_limit=15, user_limit=60, window_seconds=3600))],
)
async def chat_stream(
    payload: ChatStreamRequest,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache: CacheAndRateLimitService = Depends(get_cache_service),
) -> StreamingResponse:
    service = AiChatService(db, cache)
    generator = service.stream_reply(
        session_token=payload.session_token,
        message=payload.message,
        user=user,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/sessions", response_model=list[ChatSessionOut])
async def list_sessions(
    user: User | None = Depends(get_optional_user),
    session_token: str | None = Query(default=None, max_length=128),
    db: AsyncSession = Depends(get_db),
) -> list[ChatSessionOut]:
    if user is not None:
        stmt = (
            select(ChatSession)
            .where(ChatSession.user_id == user.id)
            .order_by(ChatSession.last_seen_at.desc())
            .limit(30)
        )
    elif session_token:
        stmt = select(ChatSession).where(ChatSession.session_token == session_token)
    else:
        return []
    rows = (await db.execute(stmt)).scalars().all()
    return [
        ChatSessionOut(
            id=r.id,
            session_token=r.session_token,
            title=r.title,
            last_seen_at=r.last_seen_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/sessions/{session_token}/messages", response_model=list[ChatMessageOut])
async def get_session_messages(
    session_token: str,
    limit: int = Query(default=40, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[ChatMessageOut]:
    session = (
        await db.execute(select(ChatSession).where(ChatSession.session_token == session_token))
    ).scalar_one_or_none()
    if session is None:
        return []
    rows = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        ChatMessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            mode=m.mode,
            tool_calls=list(m.tool_calls or []),
            referenced_recipe_ids=list(m.referenced_recipe_ids or []),
            ai_meta=dict(m.ai_meta or {}),
            created_at=m.created_at,
        )
        for m in reversed(rows)
    ]
