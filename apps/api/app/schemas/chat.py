from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ChatStreamRequest(BaseModel):
    session_token: str = Field(min_length=4, max_length=128)
    message: str = Field(min_length=1, max_length=2000)


class ChatMessageOut(BaseModel):
    id: int
    role: str
    content: str
    mode: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    referenced_recipe_ids: list[str] = Field(default_factory=list)
    ai_meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ChatSessionOut(BaseModel):
    id: uuid.UUID
    session_token: str
    title: str
    last_seen_at: datetime
    created_at: datetime
