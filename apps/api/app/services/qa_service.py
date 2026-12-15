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
from app.models.recipe import Dish, Ingredient, Recipe, RecipeIngredient, RecipeStep, RecipeTag, Tag
from app.services.ingredient_catalog import (
    COMPOUND_INGREDIENT_SPLITS,
    find_missing_step_seasonings,
    lookup_ingredient_spec,
    strip_ingredient_modifiers,
)
from app.services.region_catalog import normalize_region

logger = logging.getLogger("xmetai.qa")

REVIEWER_NAME = "deepseek-qa-v2"

HEAT_LEVELS_CN = ("小火", "中小火", "中火", "中大火", "大火")
VALID_CUISINES = (
    "川菜", "粤菜", "湘菜", "鲁菜", "苏菜", "浙菜", "闽菜", "徽菜",
    "东北菜", "西北菜", "云南菜", "新疆菜",
    "饮品茶饮", "甜品烘焙", "面点小吃", "汤羹粥品", "凉菜卤味", "家常菜",
)
DRINK_NAME_MARKERS = ("茶", "汁", "饮", "奶茶", "拿铁", "咖啡", "露", "豆浆")
COUNTABLE_UNITS = ("个", "根", "颗", "瓣", "片", "块", "只", "条", "朵")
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

QA_SYSTEM_PROMPT = """你是中式菜谱的资深质检编辑，负责把菜谱整理成真正“新手零翻车”的保姆级标准，并对菜名、分类、食材、步骤与地域做全维度 AI 审查。
你必须完成六件事：
1. **清洗菜名与审查分类（clean_name / summary / cuisine / tags）**：
   - 若原菜谱为英文/外文，**必须完整翻译为地道、自然的简体中文**（包括菜名、简介、标准食材名与每一步骤，并将盎司/磅/杯/华氏度精准换算为克/毫升/摄氏度）；
   - clean_name：去掉源站营销前缀（如「【膳食】」「早餐之」「秘制」等），保留地道中文菜名；
   - cuisine：必须从严格白名单选出最贴切的一项：川菜/粤菜/湘菜/鲁菜/苏菜/浙菜/闽菜/徽菜/东北菜/西北菜/云南菜/新疆菜/饮品茶饮/甜品烘焙/面点小吃/汤羹粥品/凉菜卤味/家常菜（茶饮/果汁必须归为「饮品茶饮」，甜羹/甜品归「甜品烘焙」或「汤羹粥品」，绝不能把饮料归到「家常菜」）；
   - tags：输出 3–5 个精准标签。
2. **规范化并补全备料清单（ingredients 主料 + seasonings 调味与香辛料）**：
   - 食材名必须纯净标准，**禁止把括号选材说明写进食材名**（例如不能写「猪肉(肥三瘦七)」，应写标准名「五花肉」或「猪肉」，把「肥三瘦七」放进 prep_note）；
   - 必须把「葱姜蒜」「葱姜」「姜蒜」「油盐」等复合词拆分为独立标准食材（小葱、姜、大蒜）；
   - 必须反查全部步骤，把步骤中出现但原清单遗漏的每一种食材和调料 100% 补全；
   - **禁止只写「适量/少许」**，给出合理精确数值（quantity + unit）；仅当单位是克/毫升时才在 household_ref 里给生活参照（如「约1瓷勺」「约2个500ml矿泉水瓶盖」）；**如果是「个/根/颗/瓣/片/块」等本身直观的单位，household_ref 必须填 null，不要硬写废话（如不要给 3个鸡蛋 写「约1个普通鸡蛋」）**。
3. **改写每一步的措辞**：动词开头、短句、每步不超过 85 字，专业词首次出现加括号解释，且每步必须包含至少一个具体数字。
4. **补全火候、时长与判据**：火力档只能是 小火/中小火/中火/中大火/大火 或 null；时长写秒数区间并给出可观察判据。
5. **补充失败提示、安全提示与风味地域**：中国菜必须给出标准省级行政区全称（如 北京市/上海市/浙江省/四川省/广东省/香港特别行政区 等，不要把「江南/华北/川渝」写成 province，可写在 note 里）和代表城市；国外菜 province 填标准中文国家名（如 英国/意大利/日本/泰国），**绝不要写“全国流传”**。
6. **给出 4 维客观评分（0-100）**：clarity、completeness、safety、authenticity。

严格禁止（防幻觉红线）：
- 新增、删除或合并步骤，输出 steps 数量必须与输入完全一致；
- 编造原文不存在的烹饪工艺或精确热量/营养数字；
- 食材名包含括号修饰语或合并词（如 猪肉(肥三瘦七)、葱姜蒜）；
- 把茶饮/果汁归类为「家常菜」；
- 出现「炒熟即可 / 看着办 / 自行调整」等空洞表述。

只输出严格合法的 JSON，不要输出 Markdown 代码块。"""

QA_USER_TEMPLATE = """请对以下菜谱执行全维度 AI 审查与规范化，输出 JSON：
{{
  "clean_name": "清洗并中文化后的标准菜名",
  "summary": "一句诱人、克制的中文菜品简介（30-60字）",
  "cuisine": "川菜|粤菜|湘菜|鲁菜|苏菜|浙菜|闽菜|徽菜|东北菜|西北菜|云南菜|新疆菜|饮品茶饮|甜品烘焙|面点小吃|汤羹粥品|凉菜卤味|家常菜",
  "tags": ["标签1", "标签2", "标签3"],
  "ingredients": [
    {{
      "name": "纯净标准主料名（不含括号修饰语）",
      "quantity": 500,
      "unit": "克",
      "amount_text": "500克",
      "household_ref": "仅克/毫升需要生活参照，直观单位填 null",
      "prep_note": "可选选材或切配说明（如 肥三瘦七 / 去骨切丁）或 null"
    }}
  ],
  "seasonings": [
    {{
      "name": "纯净标准调料/香辛料名（拆分葱姜蒜，补齐步骤中所有调料）",
      "quantity": 15,
      "unit": "毫升",
      "amount_text": "15毫升",
      "household_ref": "约1瓷勺 / 约2个500ml矿泉水瓶盖",
      "prep_note": null
    }}
  ],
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
    "province": "标准省级行政区全称（如 浙江省/上海市/四川省）或外国中文国家名（如 意大利/日本）",
    "city": "代表城市名（如 杭州/上海/成都/博洛尼亚，不要写全国流传）",
    "latitude": 30.27,
    "longitude": 120.15,
    "note": "一句话地域风味考据（可注明江南/川渝/岭南等文化风味）"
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
    """Anti-hallucination + prep-list completeness guardrails for DeepSeek QA output."""
    issues: list[str] = []
    steps = ai_result.get("steps")
    if not isinstance(steps, list) or len(steps) != len(original_steps):
        issues.append(
            f"步骤数不一致：原菜谱 {len(original_steps)} 步，AI 返回 {len(steps) if isinstance(steps, list) else 0} 步"
        )
        return issues

    step_texts: list[str] = []
    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            issues.append(f"第 {idx} 步不是合法对象")
            continue
        instr = str(step.get("instruction") or "").strip()
        step_texts.append(instr)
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

    # Validate normalized ingredients/seasonings when provided
    all_items = list(ai_result.get("ingredients") or []) + list(ai_result.get("seasonings") or [])
    if all_items:
        listed_names: list[str] = []
        for item in all_items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            amt = str(item.get("amount_text") or "").strip()
            qty = item.get("quantity")
            listed_names.append(name)
            if name in COMPOUND_INGREDIENT_SPLITS:
                issues.append(f"备料清单未拆分复合食材：{name}")
            if "(" in name or "（" in name:
                issues.append(f"食材名「{name}」包含括号修饰语，请改为标准食材名并将说明移至 prep_note")
            if qty is None and (not amt or amt in ("适量", "少许", "若干")):
                issues.append(f"食材「{name}」不能只写适量，必须给出精确数值与生活化参照系")

        missing = find_missing_step_seasonings(step_texts, listed_names)
        if missing:
            issues.append(f"步骤中提到了以下调料，但备料清单遗漏：{', '.join(missing)}")

    # Validate cuisine classification
    cuisine = str(ai_result.get("cuisine") or "").strip()
    clean_name = str(ai_result.get("clean_name") or "").strip()
    if cuisine and cuisine not in VALID_CUISINES:
        issues.append(f"分类「{cuisine}」不在标准白名单内")
    if clean_name and any(clean_name.endswith(m) for m in DRINK_NAME_MARKERS) and cuisine == "家常菜":
        issues.append(f"「{clean_name}」属于饮品，不能分类为「家常菜」，应归为「饮品茶饮」")

    # Reject generic "全国 / 全国流传" region labels
    reg = ai_result.get("region")
    if isinstance(reg, dict):
        prov = str(reg.get("province") or "")
        city = str(reg.get("city") or "")
        if "全国" in prov or "全国" in city:
            issues.append("region 不能写“全国”或“全国流传”，请给出具体省份或文化风味片区（如 江南/川渝/岭南/华北）")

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
    """DeepSeek-powered recipe quality inspection with ingredient normalization & self-correction."""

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
                        "content": "你的输出未通过防幻觉与备料一致性校验，请仅修正以下问题并重新输出完整 JSON：\n- "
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

        norm_main = list(ai_result.get("ingredients") or [])
        norm_seas = list(ai_result.get("seasonings") or [])
        total_ings = len(norm_main) + len(norm_seas) or len(recipe.ingredients)
        overall_score = compute_overall_score(
            ai_result,
            len(orig_steps),
            total_ings,
            has_cover_image=recipe.cover_media_id is not None,
        )
        verdict = "approve" if overall_score >= 82 else "needs_revision"
        rationale = str(ai_result.get("rationale") or f"DeepSeek 质检完成，综合分 {overall_score}")

        if apply_changes:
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

            # Update normalized ingredients & seasonings (linked to base Ingredient catalog)
            if norm_main or norm_seas:
                await self.db.execute(
                    delete(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe.id)
                )
                for section, items in (("main", norm_main), ("seasoning", norm_seas)):
                    pos = 0
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        raw_name, modifier = strip_ingredient_modifiers(str(item.get("name") or ""))
                        if not raw_name:
                            continue
                        pos += 1
                        spec = lookup_ingredient_spec(raw_name)
                        canon_name = spec.canonical_name if spec else raw_name[:100]
                        ing_obj = (
                            await self.db.execute(
                                select(Ingredient).where(Ingredient.canonical_name == canon_name)
                            )
                        ).scalar_one_or_none()
                        # Only add clean short Chinese ingredient names to pending review; skip noisy/English phrases
                        if (
                            ing_obj is None
                            and len(canon_name) <= 16
                            and re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9·]+", canon_name)
                        ):
                            ing_obj = Ingredient(
                                canonical_name=canon_name,
                                category=(spec.category if spec else ("调味" if section == "seasoning" else "主料")),
                                nutrition_per_100g={"review_status": "pending"},
                            )
                            self.db.add(ing_obj)
                            await self.db.flush()

                        qty_val = item.get("quantity")
                        qty = Decimal(str(qty_val)) if isinstance(qty_val, (int, float)) else None
                        unit = str(item.get("unit") or "").strip()[:32] or None
                        amt_text = str(item.get("amount_text") or "").strip()
                        if not amt_text and qty is not None:
                            amt_text = f"{qty_val}{unit or ''}"
                        prep_note = str(item.get("prep_note") or modifier or "").strip()
                        href = str(item.get("household_ref") or "").strip()
                        # Drop redundant household ref for intuitive countable units like 个/根/瓣
                        if unit in COUNTABLE_UNITS:
                            href = ""
                        note_parts = [p for p in (prep_note, href) if p]
                        final_note = " · ".join(note_parts) if note_parts else None

                        self.db.add(
                            RecipeIngredient(
                                recipe_id=recipe.id,
                                ingredient_id=ing_obj.id if ing_obj is not None else None,
                                section=section,
                                raw_name=canon_name[:120],
                                normalized_name=canon_name.lower(),
                                amount_text=amt_text[:80],
                                quantity=qty,
                                unit=unit,
                                note=final_note[:160] if final_note else None,
                                position=pos,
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

            clean_name = str(ai_result.get("clean_name") or "").strip()
            if clean_name:
                recipe.name = clean_name[:160]
            ai_summary = str(ai_result.get("summary") or "").strip()
            if ai_summary:
                recipe.summary = ai_summary[:500]
            ai_cuisine = str(ai_result.get("cuisine") or "").strip()
            if ai_cuisine in VALID_CUISINES:
                recipe.cuisine = ai_cuisine

            ai_tags = [str(t).strip() for t in (ai_result.get("tags") or []) if str(t).strip()][:5]
            if ai_tags:
                await self.db.execute(delete(RecipeTag).where(RecipeTag.recipe_id == recipe.id))
                for tname in dict.fromkeys(ai_tags):
                    tag_obj = (
                        await self.db.execute(select(Tag).where(Tag.name == tname[:64]))
                    ).scalar_one_or_none()
                    if tag_obj is None:
                        tag_obj = Tag(name=tname[:64])
                        self.db.add(tag_obj)
                        await self.db.flush()
                    self.db.add(RecipeTag(recipe_id=recipe.id, tag_id=tag_obj.id))

            recipe.review_score = Decimal(str(overall_score))
            recipe.version += 1

            dish = (
                await self.db.execute(select(Dish).where(Dish.id == recipe.dish_id))
            ).scalar_one_or_none()
            if dish is not None:
                if ai_cuisine in VALID_CUISINES:
                    dish.cuisine = ai_cuisine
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
                    ) and (dish.geo_precision in ("pending", "national") or "全国" in dish.city):
                        norm = normalize_region(prov, city, float(lat), float(lng))
                        dish.province = norm.province[:64]
                        dish.city = norm.city[:64]
                        dish.latitude = float(norm.latitude if norm.latitude is not None else lat)
                        dish.longitude = float(norm.longitude if norm.longitude is not None else lng)
                        dish.geo_precision = "city" if norm.city else "province"
                        raw_note = str(reg.get("note") or "").strip()
                        if norm.cultural_region and norm.cultural_region not in raw_note:
                            raw_note = f"{norm.cultural_region}风味 · {raw_note}" if raw_note else f"{norm.cultural_region}风味"
                        dish.geo_note = raw_note[:300]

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

        cache_keys = [f"recipe:detail:{recipe.id}", f"recipe:detail:{recipe.slug}", "stats:overview", "map:regions"]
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
            "ingredients_count": len(norm_main),
            "seasonings_count": len(norm_seas),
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
            "max_tokens": 2600,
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
