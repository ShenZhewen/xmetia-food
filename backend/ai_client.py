from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


class DeepSeekClient:
    """Small OpenAI-compatible DeepSeek client using only the standard library."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ):
        self.api_key = (api_key or os.getenv("DEEPSEEK_API_KEY", "")).strip()
        self.model = model or os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.base_url = (
            base_url
            or os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        ).rstrip("/")

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def rewrite_reply(
        self,
        message: str,
        response: dict[str, Any],
    ) -> str:
        if not self.configured:
            raise RuntimeError("DeepSeek API Key 未配置")

        recipe_context = self._recipe_context(response)
        system_prompt = (
            "你是家庭菜谱助手“灶见”。请根据给定的本地菜谱事实，用自然、克制的中文"
            "回答用户，2到4句话即可。不要改变菜名、份量、时间或安全提示，不要编造"
            "上下文里不存在的营养数据。若这是按现有食材组合的菜谱，明确提醒用户按"
            "家中实际调味料调整。只输出给用户看的正文，不要输出 JSON、标题或列表。"
        )
        user_prompt = (
            f"用户消息：{message}\n\n"
            f"本轮菜谱事实：{json.dumps(recipe_context, ensure_ascii=False)}\n\n"
            f"本地系统原始回复：{response.get('reply', '')}"
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.45,
            "max_tokens": 260,
            "stream": False,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "XMetaiFood/0.2",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=25) as result:
                data = json.loads(result.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"DeepSeek 请求失败（{error.code}）：{detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"DeepSeek 网络连接失败：{error.reason}") from error

        try:
            content = data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise RuntimeError("DeepSeek 返回格式不正确") from error
        if not content:
            raise RuntimeError("DeepSeek 返回了空内容")
        return content

    @staticmethod
    def _recipe_context(response: dict[str, Any]) -> dict[str, Any]:
        recipe = response.get("recipe") or {}
        suggestions = response.get("suggestions") or []
        return {
            "mode": response.get("mode"),
            "primary_recipe": {
                "name": recipe.get("name"),
                "cuisine": recipe.get("cuisine"),
                "time_minutes": recipe.get("time_minutes"),
                "servings": recipe.get("servings"),
                "tags": recipe.get("tags", []),
                "ingredients": recipe.get("ingredients", []),
                "steps": recipe.get("steps", []),
            },
            "suggestions": [
                {
                    "name": item.get("name"),
                    "summary": item.get("summary"),
                    "time_minutes": item.get("time_minutes"),
                    "tags": item.get("tags", []),
                }
                for item in suggestions[:4]
            ],
        }
