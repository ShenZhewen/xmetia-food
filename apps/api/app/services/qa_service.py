from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.redis_client import CacheAndRateLimitService
from app.models.ingestion import RecipeReviewRun, RecipeRevision
from app.models.recipe import Recipe, RecipeStep

logger = logging.getLogger("xmetai.qa")

REVIEWER_NAME = "deepseek-qa-v2"

HEAT_LEVELS_CN = ("小火", "中小火", "中火", "中大火", "大火")
HEAT_TO_ENUM = {
    "小火": "low",
    "中小火": "low",
    "中火": "medium",
    "中大火": "high",
    "大火": "high",
}

VAGUE_PHRASES = (
    "炒熟即可",
    "煮熟即可",
    "看着办",
    "自行调整",
    "酌情",
    "翻炒均匀即可",
    "即可出锅",
)

COOKING_DURATION_BOUNDS: dict[str, tuple[int, int]] = {
    "爆香": (5, 120),
    "炒": (20, 600),
    "煎": (40, 1200),
    "炸": (20, 1200),
    "炖": (300, 10800),
    "焖": (180, 7200),
    "蒸": (120, 5400),
    "煮": (60, 3600),
    "烤": (180, 10800),
    "收汁": (20, 600),
    "凉拌": (0, 600),
    "腌制": (60, 86400),
    "预处理": (0, 14400),
    "其他": (0, 14400),
}

QA_SYSTEM_PROMPT = """你是中式菜谱的资深质检编辑，负责用“保姆级”标准质检并规范化家常菜谱。
只允许做四件事：
1. 改写每一步的措辞：动词开头、短句、每步不超过 85 字，专业词首次出现加括号解释；
2. 为每一步补全火力档（小火/中小火/中火/中大火/大火 或 null）、时长区间（秒）和可观察的结束判据；
3. 为整道菜补充失败提示（糊锅、出水、粘锅、过咸怎么办）、食品安全提示与所属风味地域（如 江南/川渝/岭南/齐鲁/东北/湘赣/闽台/华北/西北 等具体或宽泛地域，绝不要写“全国流传”）；
4. 给出客观分项评分（0-100）：clarity(清晰度)、completeness(完整度)、safety(安全性)、authenticity(合理性)。

严格禁止（防幻觉红线）：
- 新增、删除或合并步骤，输出 steps 数量必须与输入完全一致；
- 新增食材，或改动任何主料/调味料名称与用量；
- 编造原文不存在的烹饪工艺或精确热量/营养数字；
- 出现“炒熟即可 / 看着办 / 自行调整”等空洞表述。

每一步的 instruction 必须包含至少一个具体数字（尺寸、时长、温度或用量）。
只输出严格合法的 JSON，不要输出 Markdown 代码块。"""

QA_USER_TEMPLATE = """请质检并规范化以下菜谱，输出 JSON：
{{
  "steps": [
    {{
      "instruction": "改写后的步骤（动词开头，含具体数字）",
      "heat": "小火|中小火|中火|中大火|大火 或 null",
      "duration_seconds": [最少秒, 最多秒] 或 null,
      "criterion": "可观察的结束判据（如：汤汁收至微稠起泡）",
      "method": "爆香|炒|煎|炸|炖|焖|蒸|煮|烤|收汁|凉拌|腌制|预处理|其他",
      "safety_note": "可选安全提示或 null"
    }}
  ],
  "time_minutes": 20,
  "region": {{
    "province": "江南 或 具体省份（如 四川省/广东省/浙江省，不要写全国）",
    "city": "代表城市或风味片区（如 太湖流域/成都市/杭州市，不要写全国流传）",
    "latitude": 30.27,
    "longitude": 120.15,
    "note": "一句话地域风味考据"
  }},
  "failure_hints": ["防翻车提示1", "防翻车提示2"],
  "scores": {{
    "clarity": 90,
    "completeness": 88,
    "safety": 95,
    "authenticity": 90
  }},
  "rationale": "一句话质检总结"
}}

原始菜谱：
{payload}"""


def validate_qa_output(
    original_steps: list[str],
    ai_result: dict[str, Any],
) -> list[str]:
    """Anti-hallucination guardrails for DeepSeek QA output."""
    issues: list[str] = []
    steps = ai_result.get("steps")
    if not isinstance(steps, list) or len(steps) != len(original_steps):
        issues.append(
            f"步骤数不一致：原菜谱 {len(original_steps)} 步，AI 返回 {len(steps) if isinstance(steps, list) else 0} 步"
        )
        return issues

    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            issues.append(f"第 {idx} 步不是合法对象")
            continue
        instr = str(step.get("instruction") or "").strip()
        if not instr:
            issues.append(f"第 {idx} 步内容为空")
        elif len(instr) > 120:
            issues.append(f"第 {idx} 步过长（{len(instr)} 字）")
        if any(vague in instr for vague in VAGUE_PHRASES):
            issues.append(f"第 {idx} 步包含模糊表述（如炒熟即可/看着办）")
        if not re.search(r"\d", instr):
            issues.append(f"第 {idx} 步缺少量化数字（尺寸/时长/用量/温度）")

        heat = step.get("heat")
        if heat is not None and heat not in HEAT_LEVELS_CN:
            issues.append(f"第 {idx} 步火力档不合法：{heat}")

        dur = step.get("duration_seconds")
        method = str(step.get("method") or "其他")
        if dur is not None:
            if (
                not isinstance(dur, list)
                or len(dur) != 2
                or not all(isinstance(x, (int, float)) for x in dur)
                or dur[0] < 0
                or dur[1] < dur[0]
            ):
                issues.append(f"第 {idx} 步 duration_seconds 格式不合法")
            else:
                lo, hi = COOKING_DURATION_BOUNDS.get(method, (0, 14400))
                if dur[1] > hi * 1.5 or dur[0] < max(0, lo // 2):
                    issues.append(f"第 {idx} 步（{method}）时长 {dur} 超出常识区间 [{lo}, {hi}]")

    return issues


def compute_overall_score(
    ai_result: dict[str, Any],
    step_count: int,
    ing_count: int,
    *,
    has_cover_image: bool = True,
) -> float:
    scores = ai_result.get("scores") or {}
    numeric = [
        float(scores[k])
        for k in ("clarity", "completeness", "safety", "authenticity")
        if isinstance(scores.get(k), (int, float))
    ]
    base = sum(numeric) / len(numeric) if numeric else 82.0
    if step_count < 3:
        base -= 10
    if ing_count < 2:
        base -= 10
    if not has_cover_image:
        base -= 4
    return round(max(0.0, min(100.0, base)), 2)


class AiQaService:
    """DeepSeek-powered recipe quality inspection with anti-hallucination self-correction."""

    def __init__(
        self,
        db: AsyncSession,
        cache: CacheAndRateLimitService,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.cache = cache
        self.settings = settings or get_settings()

    async def inspect_recipe(
        self,
        recipe_id: uuid.UUID,
        *,
        apply_changes: bool = True,
    ) -> dict[str, Any]:
        if not self.settings.deepseek_configured:
            raise AppError("AI_NOT_CONFIGURED", "DeepSeek API Key 未配置，无法执行 AI 质检", status_code=503)

        recipe = (
            await self.db.execute(
                select(Recipe)
                .where(Recipe.id == recipe_id, Recipe.deleted_at.is_(None))
                .options(
                    selectinload(Recipe.ingredients),
                    selectinload(Recipe.steps),
                )
            )
        ).scalar_one_or_none()
        if recipe is None:
            raise AppError("RECIPE_NOT_FOUND", "未找到待质检菜谱", status_code=404)

        started = time.perf_counter()
        orig_steps = [s.instruction for s in sorted(recipe.steps, key=lambda x: x.position)]
        payload = {
            "name": recipe.name,
            "cuisine": recipe.cuisine,
            "difficulty": recipe.difficulty,
            "servings": recipe.servings,
            "time_minutes": recipe.time_minutes,
            "ingredients": [
                {"name": i.raw_name, "amount": i.amount_text}
                for i in recipe.ingredients
                if i.section != "seasoning"
            ],
            "seasonings": [
                {"name": i.raw_name, "amount": i.amount_text}
                for i in recipe.ingredients
                if i.section == "seasoning"
            ],
            "steps": orig_steps,
            "tips": list(recipe.tips or []),
        }

        messages: list[dict[str, str]] = [
            {"role": "system", "content": QA_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": QA_USER_TEMPLATE.format(
                    payload=json.dumps(payload, ensure_ascii=False, indent=2)
                ),
            },
        ]

        ai_result: dict[str, Any] | None = None
        last_issues: list[str] = []

        # Up to 2 passes: pass 2 feeds validation issues back for self-correction
        for attempt in range(1, 3):
            raw_content = await self._call_deepseek_json(messages)
            try:
                parsed = json.loads(raw_content)
            except json.JSONDecodeError as exc:
                last_issues = [f"JSON 解析失败: {exc}"]
                messages.append({"role": "assistant", "content": raw_content})
                messages.append(
                    {
                        "role": "user",
                        "content": "上一次输出不是合法 JSON，请严格只输出合法 JSON 对象。",
                    }
                )
                continue

            issues = validate_qa_output(orig_steps, parsed)
            if not issues:
                ai_result = parsed
                break
            last_issues = issues
            if attempt == 1:
                messages.append({"role": "assistant", "content": raw_content})
                messages.append(
                    {
                        "role": "user",
                        "content": "你的输出未通过防幻觉质检，请仅修正以下问题并重新输出完整 JSON：\n- "
                        + "\n- ".join(issues),
                    }
                )

        latency_ms = int((time.perf_counter() - started) * 1000)

        if ai_result is None:
            rationale = "AI 质检未通过防幻觉校验：" + "; ".join(last_issues[:4])
            self.db.add(
                RecipeReviewRun(
                    recipe_id=recipe.id,
                    dish_id=recipe.dish_id,
                    reviewer_type="ai",
                    reviewer_name=REVIEWER_NAME,
                    reviewer_model=self.settings.deepseek_model,
                    verdict="needs_revision",
                    scores={"passed": False, "latency_ms": latency_ms},
                    rationale=rationale,
                )
            )
            await self.db.commit()
            return {
                "recipe_id": str(recipe.id),
                "name": recipe.name,
                "passed": False,
                "verdict": "needs_revision",
                "issues": last_issues,
                "latency_ms": latency_ms,
            }

        overall_score = compute_overall_score(
            ai_result,
            len(orig_steps),
            len(recipe.ingredients),
            has_cover_image=recipe.cover_media_id is not None,
        )
        verdict = "approve" if overall_score >= 82 else "needs_revision"
        rationale = str(ai_result.get("rationale") or f"DeepSeek 质检完成，综合分 {overall_score}")

        if apply_changes:
            # Record revision snapshot before modifying steps
            rev_count = int(
                (
                    await self.db.execute(
                        select(func.count(RecipeRevision.id)).where(
                            RecipeRevision.recipe_id == recipe.id
                        )
                    )
                ).scalar_one()
            )
            self.db.add(
                RecipeRevision(
                    recipe_id=recipe.id,
                    revision_no=rev_count + 1,
                    status=recipe.status,
                    payload={"before_steps": orig_steps, "ai_result": ai_result},
                    change_reason=f"DeepSeek AI QA ({self.settings.deepseek_model})",
                    created_by=REVIEWER_NAME,
                )
            )

            # Preserve existing per-step media_id when rewriting step instructions
            existing_media_by_pos = {
                s.position: s.media_id for s in recipe.steps if s.media_id is not None
            }
            await self.db.execute(delete(RecipeStep).where(RecipeStep.recipe_id == recipe.id))
            for pos, st in enumerate(ai_result["steps"], start=1):
                instr = str(st.get("instruction") or "").strip()
                criterion = str(st.get("criterion") or "").strip()
                if criterion and criterion not in instr:
                    instr = f"{instr}（判据：{criterion}）"
                dur = st.get("duration_seconds")
                dur_mid = int((dur[0] + dur[1]) / 2) if isinstance(dur, list) and len(dur) == 2 else None
                heat_cn = st.get("heat")
                heat_enum = HEAT_TO_ENUM.get(heat_cn) if isinstance(heat_cn, str) else None
                self.db.add(
                    RecipeStep(
                        recipe_id=recipe.id,
                        position=pos,
                        instruction=instr,
                        duration_seconds=dur_mid,
                        heat_level=heat_enum,
                        safety_note=str(st.get("safety_note") or "").strip() or None,
                        media_id=existing_media_by_pos.get(pos),
                    )
                )

            hints = [str(h).strip() for h in ai_result.get("failure_hints", []) if str(h).strip()]
            if hints:
                existing_tips = list(recipe.tips or [])
                merged_tips = existing_tips + [h for h in hints if h not in existing_tips]
                recipe.tips = merged_tips[:8]

            if isinstance(ai_result.get("time_minutes"), (int, float)) and ai_result["time_minutes"] > 0:
                recipe.time_minutes = int(ai_result["time_minutes"])
            recipe.review_score = Decimal(str(overall_score))
            recipe.version += 1

            # Update Dish region if DeepSeek returned a valid non-generic region
            reg = ai_result.get("region")
            if isinstance(reg, dict) and reg.get("province") and reg.get("city"):
                prov = str(reg["province"]).strip()
                city = str(reg["city"]).strip()
                lat = reg.get("latitude")
                lng = reg.get("longitude")
                if (
                    prov
                    and city
                    and "全国" not in prov
                    and "全国" not in city
                    and isinstance(lat, (int, float))
                    and isinstance(lng, (int, float))
                    and -90 <= lat <= 90
                    and -180 <= lng <= 180
                ):
                    from app.models.recipe import Dish

                    dish = (
                        await self.db.execute(select(Dish).where(Dish.id == recipe.dish_id))
                    ).scalar_one_or_none()
                    if dish is not None and (dish.geo_precision in ("pending", "national") or "全国" in dish.city):
                        dish.province = prov[:64]
                        dish.city = city[:64]
                        dish.latitude = float(lat)
                        dish.longitude = float(lng)
                        dish.geo_precision = "province"
                        dish.geo_note = str(reg.get("note") or "")[:300]

        self.db.add(
            RecipeReviewRun(
                recipe_id=recipe.id,
                dish_id=recipe.dish_id,
                reviewer_type="ai",
                reviewer_name=REVIEWER_NAME,
                reviewer_model=self.settings.deepseek_model,
                verdict=verdict,
                scores={
                    **(ai_result.get("scores") or {}),
                    "overall": overall_score,
                    "passed": True,
                    "latency_ms": latency_ms,
                },
                rationale=rationale,
            )
        )
        await self.db.commit()

        # Invalidate Redis caches for this recipe
        cache_keys = [f"recipe:detail:{recipe.id}", f"recipe:detail:{recipe.slug}", "stats:overview"]
        if recipe.legacy_id:
            cache_keys.append(f"recipe:detail:{recipe.legacy_id}")
        await self.cache.delete(*cache_keys)

        return {
            "recipe_id": str(recipe.id),
            "name": recipe.name,
            "passed": True,
            "verdict": verdict,
            "review_score": overall_score,
            "scores": ai_result.get("scores") or {},
            "rationale": rationale,
            "steps_count": len(ai_result["steps"]),
            "latency_ms": latency_ms,
        }

    async def _call_deepseek_json(self, messages: list[dict[str, str]]) -> str:
        url = f"{self.settings.deepseek_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.deepseek_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.deepseek_model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 2200,
            "response_format": {"type": "json_object"},
            "stream": False,
        }

        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=max(45, self.settings.deepseek_timeout_seconds)) as client:
                    resp = await client.post(url, headers=headers, json=body)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise httpx.HTTPStatusError(
                            f"Transient HTTP {resp.status_code}",
                            request=resp.request,
                            response=resp,
                        )
                    resp.raise_for_status()
                    data = resp.json()
                    content = str(data["choices"][0]["message"]["content"]).strip()
                    if content.startswith("```"):
                        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.S)
                    return content
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(1.5 * (attempt + 1))
        raise AppError("DEEPSEEK_UPSTREAM_ERROR", f"DeepSeek 质检调用失败: {last_exc}", status_code=502)
