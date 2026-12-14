from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from recipe_store import RecipeStore


@dataclass
class Preferences:
    servings: int = 2
    max_minutes: int | None = None
    tags: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)


class ChatEngine:
    TAG_WORDS = {
        "减脂": "减脂",
        "低脂": "减脂",
        "健身": "高蛋白",
        "高蛋白": "高蛋白",
        "清淡": "清淡",
        "快手": "快手",
        "下饭": "下饭",
        "素食": "素食",
        "素菜": "素食",
    }

    AMOUNT_DEFAULTS = {
        "鸡蛋": "3个",
        "蘑菇": "200克",
        "金针菇": "200克",
        "杏鲍菇": "2根",
        "鸡胸肉": "300克",
        "鸡腿肉": "350克",
        "鸡翅": "10个",
        "五花肉": "350克",
        "里脊肉": "300克",
        "牛腩": "500克",
        "虾仁": "250克",
        "鲈鱼": "1条（约600克）",
        "排骨": "500克",
        "豆腐": "1盒（约400克）",
        "番茄": "2个",
        "西兰花": "1颗",
        "土豆": "2个",
        "青椒": "2个",
        "茄子": "2根",
        "香菇": "6朵",
        "蘑菇": "200克",
        "青菜": "300克",
        "黄瓜": "1根",
        "米饭": "2碗",
        "面条": "200克",
        "生菜": "250克",
        "菠菜": "300克",
        "白菜": "半颗",
        "芹菜": "250克",
    }

    COMMON_INGREDIENTS = {
        "蘑菇",
        "金针菇",
        "杏鲍菇",
        "生菜",
        "菠菜",
        "白菜",
        "芹菜",
        "洋葱",
        "胡萝卜",
        "木耳",
        "豆芽",
        "玉米",
        "南瓜",
        "山药",
        "粉丝",
        "年糕",
    }

    INGREDIENT_ALIASES = {
        "西红柿": "番茄",
        "番茄": "番茄",
        "鸡腿": "鸡腿肉",
        "鸡胸": "鸡胸肉",
        "土豆": "土豆",
        "马铃薯": "土豆",
        "花菜": "西兰花",
        "鱼": "鲈鱼",
        "牛肉": "牛腩",
        "牛肉块": "牛腩",
        "青菜": "青菜",
        "小白菜": "青菜",
        "虾": "虾仁",
        "蘑菇": "蘑菇",
        "口蘑": "蘑菇",
        "平菇": "蘑菇",
    }

    def __init__(self, store: RecipeStore):
        self.store = store
        self.sessions: dict[str, dict[str, Any]] = {}
        self.catalog = self.store.ingredient_catalog()
        self.known_ingredients = (
            self.catalog
            | self.COMMON_INGREDIENTS
            | set(self.INGREDIENT_ALIASES.values())
        )

    def reply(self, session_id: str, message: str) -> dict[str, Any]:
        message = message.strip()
        if not message:
            raise ValueError("消息不能为空")

        session = self.sessions.setdefault(
            session_id,
            {"messages": [], "last_recipe_ids": []},
        )
        session["messages"].append({"role": "user", "content": message})

        preferences = self._parse_preferences(message)
        ingredients = self._extract_ingredients(message)
        exact = self._find_exact_recipe(message)

        if exact:
            response = self._exact_recipe_response(exact, message)
        elif ingredients:
            response = self._ingredient_response(ingredients, preferences)
        else:
            response = self._discovery_response(preferences)

        session["last_recipe_ids"] = [
            item["id"] for item in response["suggestions"]
        ]
        session["messages"].append(
            {"role": "assistant", "content": response["reply"]}
        )
        response["session_id"] = session_id
        return response

    def _find_exact_recipe(self, message: str) -> dict[str, Any] | None:
        normalized = message.lower()
        candidates: list[tuple[int, dict[str, Any]]] = []
        for recipe in self.store.all():
            names = [recipe["name"], *recipe.get("aliases", [])]
            for name in names:
                if name.lower() in normalized:
                    candidates.append((len(name), recipe))
        if not candidates:
            return None
        candidates.sort(key=lambda item: -item[0])
        return candidates[0][1]

    def _parse_preferences(self, message: str) -> Preferences:
        servings = 2
        serving_match = re.search(r"(\d+)\s*(?:人|位|份)", message)
        if serving_match:
            servings = max(1, min(12, int(serving_match.group(1))))
        elif "一个人" in message or "单人" in message:
            servings = 1

        max_minutes = None
        minute_match = re.search(r"(\d+)\s*(?:分钟|min)", message, flags=re.IGNORECASE)
        if minute_match:
            max_minutes = max(5, min(240, int(minute_match.group(1))))
        elif "半小时" in message:
            max_minutes = 30
        elif "一小时" in message:
            max_minutes = 60

        tags: list[str] = []
        for word, tag in self.TAG_WORDS.items():
            if word in message and tag not in tags:
                tags.append(tag)

        avoid: list[str] = []
        for ingredient in sorted(self.known_ingredients, key=len, reverse=True):
            if ingredient in message and re.search(rf"(?:不吃|忌口|不要){ingredient}", message):
                avoid.append(ingredient)

        return Preferences(
            servings=servings,
            max_minutes=max_minutes,
            tags=tags,
            avoid=avoid,
        )

    def _extract_ingredients(self, message: str) -> list[str]:
        found: list[tuple[int, str]] = []
        normalized = message
        for alias, canonical in sorted(
            self.INGREDIENT_ALIASES.items(),
            key=lambda item: len(item[0]),
            reverse=True,
        ):
            if alias in normalized:
                found.append((normalized.index(alias), canonical))

        for ingredient in sorted(self.known_ingredients, key=len, reverse=True):
            if ingredient in normalized:
                found.append((normalized.index(ingredient), ingredient))

        ordered: list[str] = []
        for _, ingredient in sorted(found, key=lambda item: item[0]):
            if ingredient not in ordered:
                ordered.append(ingredient)
        return ordered

    def _exact_recipe_response(
        self,
        recipe: dict[str, Any],
        message: str,
    ) -> dict[str, Any]:
        note = ""
        if "辣" in message and "辣" not in recipe.get("tags", []):
            note = " 这道菜默认不重辣，辣椒可以按口味增减。"
        reply = (
            f"找到「{recipe['name']}」了。它属于{recipe['cuisine']}，"
            f"大约 {recipe['time_minutes']} 分钟，适合 {recipe['servings']} 人。"
            f"下方已经把食材、步骤和关键火候整理好了。{note}"
        )
        return {
            "reply": reply,
            "mode": "curated",
            "recipe": recipe,
            "suggestions": [recipe],
        }

    def _ingredient_response(
        self,
        ingredients: list[str],
        preferences: Preferences,
    ) -> dict[str, Any]:
        candidates = self.store.matching_ingredients(ingredients)
        filtered: list[dict[str, Any]] = []
        for recipe, _ in candidates:
            if preferences.max_minutes and recipe["time_minutes"] > preferences.max_minutes:
                continue
            if preferences.tags and not set(preferences.tags) & set(recipe.get("tags", [])):
                continue
            if any(
                avoid in [item["name"] for item in recipe.get("ingredients", [])]
                for avoid in preferences.avoid
            ):
                continue
            filtered.append(recipe)

        likely_names = "、".join(ingredients[:6])
        if filtered:
            suggestions = filtered[:4]
            generated = self._compose_recipe(ingredients, preferences)
            names = "、".join(recipe["name"] for recipe in suggestions[:3])
            reply = (
                f"我看到你手边有{likely_names}。菜谱库里最接近的是：{names}。"
                "如果你想按现有食材直接组合，我也生成了一份下方标记为“智能搭配”的做法。"
            )
            return {
                "reply": reply,
                "mode": "hybrid",
                "recipe": generated,
                "suggestions": suggestions,
            }

        generated = self._compose_recipe(ingredients, preferences)
        reply = (
            f"现有菜谱里没有完全匹配{likely_names}的组合。我按{preferences.servings}人份、"
            f"{'、'.join(preferences.tags) if preferences.tags else '家常口味'}，"
            "生成了一份直接可做的组合菜谱。"
        )
        return {
            "reply": reply,
            "mode": "generated",
            "recipe": generated,
            "suggestions": [generated],
        }

    def _discovery_response(self, preferences: Preferences) -> dict[str, Any]:
        recipes = self.store.all()
        if preferences.max_minutes:
            recipes = [
                recipe
                for recipe in recipes
                if recipe["time_minutes"] <= preferences.max_minutes
            ]
        if preferences.tags:
            preferred = [
                recipe
                for recipe in recipes
                if set(preferences.tags) & set(recipe.get("tags", []))
            ]
            if preferred:
                recipes = preferred

        recipes = sorted(recipes, key=lambda recipe: (recipe["time_minutes"], recipe["name"]))
        suggestions = recipes[:4]
        labels = "、".join(preferences.tags) if preferences.tags else "家常"
        reply = (
            f"我先按{labels}、{preferences.servings}人份挑了几道。"
            "你也可以直接告诉我冰箱里有什么食材，或者补一句“30分钟内”。"
        )
        return {
            "reply": reply,
            "mode": "curated",
            "recipe": suggestions[0] if suggestions else None,
            "suggestions": suggestions,
        }

    def _compose_recipe(
        self,
        ingredients: list[str],
        preferences: Preferences,
    ) -> dict[str, Any]:
        core = ingredients[:5]
        if len(core) >= 3:
            name = f"{core[0]}{core[1]}{core[2]}家常小炒"
        elif len(core) == 2:
            name = f"{core[0]}炒{core[1]}"
        else:
            name = f"{core[0]}家常做法" if core else "冰箱家常小炒"

        protein_words = ("肉", "鸡", "虾", "鱼", "蛋", "豆腐", "排骨")
        has_protein = any(
            any(word in ingredient for word in protein_words)
            for ingredient in core
        )
        seasonings = [
            {"name": "食用油", "amount": "1.5汤匙"},
            {"name": "盐", "amount": "适量"},
            {"name": "生抽", "amount": "1汤匙"},
            {"name": "蒜", "amount": "2瓣"},
        ]
        if "减脂" in preferences.tags:
            seasonings = [
                {"name": "食用油", "amount": "1茶匙"},
                {"name": "盐", "amount": "适量"},
                {"name": "黑胡椒", "amount": "少许"},
                {"name": "蒜", "amount": "2瓣"},
            ]
        elif "下饭" in preferences.tags:
            seasonings.extend(
                [
                    {"name": "蚝油", "amount": "1茶匙"},
                    {"name": "辣椒", "amount": "按口味"},
                ]
            )

        prepared = []
        for ingredient in core:
            amount = self.AMOUNT_DEFAULTS.get(ingredient, "200克")
            prepared.append({"name": ingredient, "amount": amount})

        steps = [
            f"将{'、'.join(core)}分别洗净切好；肉类提前切成薄片或小块，蔬菜尽量保持大小一致。",
            "肉类或蛋类先用少许盐和一半生抽抓匀。锅烧热后放油，先下蒜末炒香。",
        ]
        if has_protein:
            steps.append("先炒肉类、蛋类或豆腐至基本熟透，再盛出，避免和蔬菜一起久炒变老。")
            steps.append("原锅放入耐炒的蔬菜，中大火翻炒至断生，再倒回蛋白质食材。")
        else:
            steps.append("按“先硬后软”的顺序下锅，中大火快速翻炒，让食材保持脆嫩。")
        steps.extend(
            [
                "加入剩余生抽、盐和喜欢的调味料，快速翻匀。出锅前尝味，按需要补充少量清水收汁。",
                f"装盘后趁热食用。此处按 {preferences.servings} 人份安排；肉类、蛋类和海鲜必须彻底做熟。",
            ]
        )

        return {
            "id": "generated-" + "-".join(core),
            "name": name,
            "aliases": [],
            "icon": "✨",
            "cuisine": "智能搭配",
            "difficulty": "简单",
            "time_minutes": 25,
            "servings": preferences.servings,
            "tags": ["AI生成", "快手", *preferences.tags],
            "ingredients": prepared,
            "seasonings": seasonings,
            "steps": steps,
            "tips": [
                "食材比例可以灵活调整，先保证总量适合锅的容量。",
                "如有食物过敏或忌口，请在下锅前再次核对所有配料。",
            ],
            "source": "基于本地精选菜谱模板组合",
            "reference_url": "",
        }

