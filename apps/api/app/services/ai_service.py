from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.redis_client import CacheAndRateLimitService
from app.models.auth import User
from app.models.chat import ChatMessage, ChatSession
from app.services.recipe_service import RecipeService

logger = logging.getLogger("xmetai.ai")

SYSTEM_PROMPT = (
    "你是家庭菜谱助手「灶见」。你必须通过提供的工具查询真实菜谱库，"
    "基于查到的结构化事实用自然、克制、有温度的中文回答用户。"
    "不要编造库中不存在的精确热量数据，不要篡改步骤中的安全提示。"
    "当用户提到冰箱里的食材、人数、耗时或口味偏好时，优先调用工具检索并给出明确推荐。"
)

AI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_recipes",
            "description": "按关键词、食材列表、标签、菜系、难度或最大耗时检索已发布菜谱",
            "parameters": {
                "type": "object",
                "properties": {
                    "q": {"type": "string", "description": "菜名或关键词"},
                    "ingredients": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "用户手头拥有的食材列表",
                    },
                    "tag": {"type": "string", "description": "标签，如 下饭/快手/减脂/高蛋白/辣"},
                    "cuisine": {"type": "string", "description": "菜系，如 川菜/粤菜/家常菜"},
                    "max_minutes": {"type": "integer", "description": "最大烹饪时间（分钟）"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recipe_detail",
            "description": "根据菜谱 slug 获取完整食材、调味料、步骤和火候提示",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "菜谱 slug"},
                },
                "required": ["slug"],
            },
        },
    },
]

TAG_KEYWORDS = {
    "减脂": "减脂",
    "低脂": "减脂",
    "健身": "高蛋白",
    "高蛋白": "高蛋白",
    "快手": "快手",
    "下饭": "下饭",
    "清淡": "清淡",
    "微辣": "微辣",
    "辣": "辣",
    "素菜": "素食",
}

CUISINE_KEYWORDS = ("川菜", "粤菜", "湘菜", "鲁菜", "苏菜", "浙菜", "东北菜", "家常菜")


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _extract_local_filters(message: str) -> dict[str, Any]:
    max_minutes: int | None = None
    m_time = re.search(r"(\d+)\s*(?:分钟|分)", message)
    if m_time:
        max_minutes = int(m_time.group(1))

    tag = ""
    for kw, mapped in TAG_KEYWORDS.items():
        if kw in message:
            tag = mapped
            break

    cuisine = ""
    for c in CUISINE_KEYWORDS:
        if c in message:
            cuisine = c
            break

    common_ingredients = [
        "鸡蛋", "番茄", "西红柿", "鸡胸肉", "鸡腿肉", "豆腐", "土豆",
        "西兰花", "蘑菇", "青椒", "五花肉", "排骨", "虾仁", "牛腩",
        "黄瓜", "花生米", "茄子", "鲈鱼", "牛肉", "猪肉",
    ]
    found_ingredients = [ing for ing in common_ingredients if ing in message]
    if "西红柿" in found_ingredients and "番茄" not in found_ingredients:
        found_ingredients = ["番茄" if x == "西红柿" else x for x in found_ingredients]

    return {
        "ingredients": found_ingredients,
        "tag": tag,
        "cuisine": cuisine,
        "max_minutes": max_minutes,
    }


class AiChatService:
    """Multi-turn, SSE streaming AI assistant with DeepSeek Tool Calling + local fallback."""

    def __init__(
        self,
        db: AsyncSession,
        cache: CacheAndRateLimitService,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.cache = cache
        self.settings = settings or get_settings()
        self.recipe_service = RecipeService(db, cache)

    async def get_or_create_session(
        self,
        session_token: str,
        user: User | None = None,
        initial_message: str = "",
    ) -> ChatSession:
        res = await self.db.execute(
            select(ChatSession).where(ChatSession.session_token == session_token)
        )
        session = res.scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if session is None:
            title = (initial_message.strip()[:28] or "新对话")
            session = ChatSession(
                session_token=session_token,
                user_id=user.id if user else None,
                title=title,
                last_seen_at=now,
            )
            self.db.add(session)
            await self.db.flush()
        else:
            session.last_seen_at = now
            if user is not None and session.user_id is None:
                session.user_id = user.id
        return session

    async def stream_reply(
        self,
        *,
        session_token: str,
        message: str,
        user: User | None = None,
    ) -> AsyncIterator[str]:
        started = time.perf_counter()
        session = await self.get_or_create_session(session_token, user, message)

        # Load recent 10 messages for multi-turn memory
        hist_rows = (
            await self.db.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == session.id)
                .order_by(ChatMessage.id.desc())
                .limit(10)
            )
        ).scalars().all()
        history = list(reversed(hist_rows))

        # Persist user message immediately
        user_msg = ChatMessage(session_id=session.id, role="user", content=message)
        self.db.add(user_msg)
        await self.db.commit()

        yield _sse(
            "meta",
            {
                "session_id": str(session.id),
                "session_token": session.session_token,
                "provider": "deepseek" if self.settings.deepseek_configured else "local",
                "model": self.settings.deepseek_model if self.settings.deepseek_configured else "local-engine",
            },
        )

        referenced_cards: list[dict[str, Any]] = []
        tool_calls_log: list[dict[str, Any]] = []
        reply_chunks: list[str] = []
        used_provider = "local"
        mode = "local-fallback"

        if self.settings.deepseek_configured:
            try:
                async for evt_type, evt_data in self._run_deepseek_with_tools(
                    message=message, history=history
                ):
                    if evt_type == "tool_call":
                        tool_calls_log.append(evt_data)
                        yield _sse("tool_call", evt_data)
                    elif evt_type == "recipes":
                        referenced_cards = evt_data.get("items", [])
                        yield _sse("recipes", evt_data)
                    elif evt_type == "delta":
                        chunk = evt_data.get("text", "")
                        reply_chunks.append(chunk)
                        yield _sse("delta", {"text": chunk})
                used_provider = "deepseek"
                mode = "deepseek-tools"
            except Exception as exc:
                logger.warning("DeepSeek stream failed, falling back to local engine: %s", exc)
                reply_chunks.clear()

        if not reply_chunks:
            local_text, local_cards = await self._run_local_fallback(message)
            referenced_cards = local_cards
            if local_cards:
                yield _sse("recipes", {"items": local_cards})
            # Stream in smooth chunks
            for idx in range(0, len(local_text), 16):
                chunk = local_text[idx : idx + 16]
                reply_chunks.append(chunk)
                yield _sse("delta", {"text": chunk})

        full_reply = "".join(reply_chunks).strip()
        latency_ms = int((time.perf_counter() - started) * 1000)
        assistant_msg = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=full_reply,
            mode=mode,
            tool_calls=tool_calls_log,
            referenced_recipe_ids=[str(c["id"]) for c in referenced_cards if c.get("id")],
            ai_meta={
                "provider": used_provider,
                "model": self.settings.deepseek_model if used_provider == "deepseek" else "local",
                "latency_ms": latency_ms,
            },
        )
        self.db.add(assistant_msg)
        await self.db.commit()

        yield _sse(
            "done",
            {
                "message_id": assistant_msg.id,
                "provider": used_provider,
                "latency_ms": latency_ms,
            },
        )

    async def _execute_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if name == "search_recipes":
            res = await self.recipe_service.search_recipes(
                q=str(arguments.get("q") or ""),
                ingredients=arguments.get("ingredients") or [],
                tag=str(arguments.get("tag") or ""),
                cuisine=str(arguments.get("cuisine") or ""),
                max_minutes=arguments.get("max_minutes"),
                page=1,
                page_size=5,
            )
            cards = [item.model_dump(mode="json") for item in res.items]
            return {"total": res.total, "recipes": cards}, cards
        if name == "get_recipe_detail":
            slug = str(arguments.get("slug") or "")
            detail = await self.recipe_service.get_recipe_detail(slug)
            data = detail.model_dump(mode="json")
            return data, [data]
        return {"error": f"Unknown tool: {name}"}, []

    async def _run_deepseek_with_tools(
        self,
        *,
        message: str,
        history: list[ChatMessage],
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in history:
            if item.role in ("user", "assistant"):
                messages.append({"role": item.role, "content": item.content})
        messages.append({"role": "user", "content": message})

        headers = {
            "Authorization": f"Bearer {self.settings.deepseek_api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.settings.deepseek_base_url.rstrip('/')}/chat/completions"

        async with httpx.AsyncClient(timeout=self.settings.deepseek_timeout_seconds) as client:
            # First pass: allow model to call tools
            first_resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": self.settings.deepseek_model,
                    "messages": messages,
                    "tools": AI_TOOLS,
                    "tool_choice": "auto",
                    "temperature": 0.4,
                    "max_tokens": 500,
                },
            )
            first_resp.raise_for_status()
            first_data = first_resp.json()
            choice_msg = first_data["choices"][0]["message"]
            tool_calls = choice_msg.get("tool_calls") or []

            if not tool_calls:
                content = (choice_msg.get("content") or "").strip()
                if content:
                    yield ("delta", {"text": content})
                return

            messages.append(choice_msg)
            collected_cards: list[dict[str, Any]] = []
            for tc in tool_calls[:3]:
                fn_name = tc["function"]["name"]
                try:
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    fn_args = {}
                yield ("tool_call", {"name": fn_name, "arguments": fn_args})
                tool_result, cards = await self._execute_tool(fn_name, fn_args)
                collected_cards.extend(cards)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(tool_result, ensure_ascii=False, default=str),
                    }
                )

            if collected_cards:
                dedup = {c["id"]: c for c in collected_cards}
                yield ("recipes", {"items": list(dedup.values())[:4]})

            # Second pass: stream final answer grounded in tool results
            async with client.stream(
                "POST",
                url,
                headers=headers,
                json={
                    "model": self.settings.deepseek_model,
                    "messages": messages,
                    "temperature": 0.45,
                    "max_tokens": 600,
                    "stream": True,
                },
            ) as stream_resp:
                stream_resp.raise_for_status()
                async for line in stream_resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data_str = line.removeprefix("data: ").strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk_json = json.loads(data_str)
                        delta = chunk_json["choices"][0]["delta"].get("content")
                        if delta:
                            yield ("delta", {"text": delta})
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue

    async def _run_local_fallback(self, message: str) -> tuple[str, list[dict[str, Any]]]:
        extracted = _extract_local_filters(message)
        res = await self.recipe_service.search_recipes(
            ingredients=extracted["ingredients"],
            tag=extracted["tag"],
            cuisine=extracted["cuisine"],
            max_minutes=extracted["max_minutes"],
            page=1,
            page_size=4,
        )
        if not res.items:
            res = await self.recipe_service.search_recipes(q=message[:20], page=1, page_size=4)
        if not res.items:
            res = await self.recipe_service.search_recipes(page=1, page_size=3)

        cards = [item.model_dump(mode="json") for item in res.items]
        if not cards:
            return "目前菜谱库还没有匹配到现成菜谱，你可以换几个常见食材再问我。", []

        top = cards[0]
        names = "、".join(f"「{c['name']}」" for c in cards[:3])
        extra = ""
        if extracted["ingredients"]:
            extra = f"根据你提到的{'、'.join(extracted['ingredients'])}，"
        reply = (
            f"{extra}为你挑出了 {len(cards)} 道最贴合的菜谱：{names}。"
            f"最推荐先做「{top['name']}」（{top['cuisine']}，约 {top['time_minutes']} 分钟，{top['difficulty']}），"
            f"{top['summary']} 点击下方菜谱卡片即可查看完整用量、步骤和火候提示。"
        )
        return reply, cards
