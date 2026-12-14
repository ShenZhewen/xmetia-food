from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import Any


INGREDIENT_ALIASES = {
    "西红柿": "番茄",
    "蕃茄": "番茄",
    "小西红柿": "圣女果",
    "鸡胸": "鸡胸肉",
    "鸡胸脯肉": "鸡胸肉",
    "鸡腿": "鸡腿肉",
    "猪里脊": "里脊肉",
    "猪里脊肉": "里脊肉",
    "五花猪肉": "五花肉",
    "猪五花肉": "五花肉",
    "土豆": "土豆",
    "马铃薯": "土豆",
    "洋芋": "土豆",
    "蒜头": "大蒜",
    "蒜瓣": "大蒜",
    "大蒜瓣": "大蒜",
    "生姜": "姜",
    "老姜": "姜",
    "小葱": "葱",
    "香葱": "葱",
    "大葱": "葱",
    "青葱": "葱",
    "生抽": "生抽",
    "生油": "食用油",
    "色拉油": "食用油",
    "植物油": "食用油",
    "玉米油": "食用油",
    "花生油": "食用油",
    "白砂糖": "白糖",
    "砂糖": "白糖",
    "绵白糖": "白糖",
    "食盐": "盐",
    "精盐": "盐",
}

SEASONING_WORDS = (
    "盐",
    "糖",
    "油",
    "酱",
    "醋",
    "料酒",
    "黄酒",
    "蚝油",
    "生抽",
    "老抽",
    "酱油",
    "胡椒",
    "花椒",
    "辣椒",
    "豆瓣",
    "味精",
    "鸡精",
    "淀粉",
    "生粉",
    "葱",
    "姜",
    "蒜",
    "香叶",
    "八角",
    "桂皮",
    "孜然",
    "咖喱",
    "芝麻",
    "香油",
    "蜂蜜",
    "白酒",
    "啤酒",
)

PROTEIN_WORDS = ("肉", "鸡", "鸭", "鱼", "虾", "蟹", "蛋", "排骨", "牛", "羊")

CUISINE_HINTS = {
    "川菜": (
        "麻婆豆腐",
        "宫保鸡丁",
        "鱼香",
        "回锅肉",
        "水煮",
        "辣子鸡",
        "夫妻肺片",
        "口水鸡",
        "酸菜鱼",
        "毛血旺",
    ),
    "粤菜": ("白灼", "豉汁", "叉烧", "煲仔", "清蒸鲈鱼", "虾饺", "烧鹅"),
    "湘菜": ("剁椒", "小炒肉", "湘西", "口味虾"),
    "东北菜": ("地三鲜", "锅包肉", "杀猪菜", "小鸡炖蘑菇", "溜肉段"),
    "上海菜": ("葱油拌面", "腌笃鲜", "四喜烤麸", "上海青"),
    "淮扬菜": ("扬州炒饭", "狮子头", "大煮干丝"),
}

QUANTITY_WORDS = {
    "零": 0,
    "半": 0.5,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}

UNIT_ALIASES = {
    "g": "克",
    "克": "克",
    "kg": "千克",
    "千克": "千克",
    "ml": "毫升",
    "毫升": "毫升",
    "l": "升",
    "升": "升",
    "个": "个",
    "只": "只",
    "条": "条",
    "根": "根",
    "颗": "颗",
    "瓣": "瓣",
    "片": "片",
    "块": "块",
    "朵": "朵",
    "把": "把",
    "勺": "勺",
    "汤匙": "汤匙",
    "大勺": "汤匙",
    "茶匙": "茶匙",
    "小勺": "茶匙",
    "碗": "碗",
    "杯": "杯",
}


@dataclass(frozen=True)
class ParsedAmount:
    text: str
    quantity: float | None
    unit: str | None


def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("\u00a0", " ").replace("\u3000", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def clean_dish_name(value: str) -> str:
    name = normalize_text(value)
    name = re.sub(r"^【[^】]+】", "", name)
    name = re.sub(r"_[^_]+$", "", name)
    name = re.sub(r"的做法(?:大全|步骤|教程)?$", "", name)
    name = re.sub(r"\s*[-—|].*$", "", name)
    return name.strip(" ：:-_")


def normalize_ingredient_name(value: str) -> str:
    name = normalize_text(value)
    name = re.sub(r"\([^)]*\)|（[^）]*）", "", name)
    name = re.sub(r"^(?:新鲜|冷冻|有机|优质|适量|少许)", "", name)
    name = name.strip(" ：:，,。-")
    return INGREDIENT_ALIASES.get(name, name)


def parse_amount(value: str) -> ParsedAmount:
    text = normalize_text(value)
    if not text:
        return ParsedAmount("", None, None)
    if text in {"适量", "少许", "若干", "按口味", "按需"}:
        return ParsedAmount(text, None, None)

    compact = text.replace(" ", "")
    number_match = re.search(r"(\d+(?:\.\d+)?)", compact)
    quantity: float | None = None
    number_text = ""
    if number_match:
        number_text = number_match.group(1)
        quantity = float(number_text)
    else:
        for word, number in QUANTITY_WORDS.items():
            if word in compact:
                quantity = number
                number_text = word
                break

    remainder = compact
    if number_text:
        remainder = compact.replace(number_text, "", 1)
    remainder = re.sub(r"^(?:约|大约|左右|多|余)", "", remainder)
    remainder = re.sub(r"(?:左右|以内)$", "", remainder)
    unit_match = re.match(r"([A-Za-z]+|[\u4e00-\u9fff]{1,3})", remainder)
    unit = None
    if unit_match:
        candidate = unit_match.group(1).lower()
        unit = UNIT_ALIASES.get(candidate)
        if unit is None and len(candidate) <= 2:
            unit = candidate
    return ParsedAmount(text, quantity, unit)


def split_ingredient(value: str) -> tuple[str, str, str]:
    text = normalize_text(value)
    parts = re.split(r"\s*[：:]\s*", text, maxsplit=1)
    if len(parts) == 2:
        raw_name, amount = parts
    else:
        spaced = re.match(
            r"^(.+?)\s+((?:(?:\d+(?:\.\d+)?|[一二两三四五六七八九十半]+)\s*.+)|(?:适量|少许|若干|按口味))$",
            text,
        )
        match = re.match(
            r"^(.*?)((?:\d+(?:\.\d+)?|[一二两三四五六七八九十半]+)\s*(?:克|千克|毫升|升|个|只|条|根|颗|瓣|片|块|朵|把|勺|汤匙|茶匙|碗|杯|g|kg|ml|l).*)$",
            text,
            flags=re.IGNORECASE,
        )
        if spaced:
            raw_name, amount = spaced.group(1), spaced.group(2)
        elif match:
            raw_name, amount = match.group(1), match.group(2)
        else:
            raw_name, amount = text, ""
    raw_name = normalize_text(raw_name)
    note_match = re.search(r"[（(]([^）)]+)[）)]", raw_name)
    note = normalize_text(note_match.group(1)) if note_match else ""
    return normalize_ingredient_name(raw_name), normalize_text(amount), note


def section_for_ingredient(name: str) -> str:
    return "seasoning" if any(word in name for word in SEASONING_WORDS) else "main"


def clean_step(value: str) -> str:
    text = normalize_text(value)
    text = re.sub(r"^步骤\s*\d+\s*[：:、.]?\s*", "", text)
    text = re.sub(r"^第\s*\d+\s*步\s*[：:、.]?\s*", "", text)
    text = re.sub(r"\s*[。；;]\s*$", "。", text)
    return text.strip()


def infer_cuisine(name: str, fallback: str = "家常菜") -> str:
    for cuisine, hints in CUISINE_HINTS.items():
        if any(hint in name for hint in hints):
            return cuisine
    return fallback


def estimate_time(name: str, steps: list[str]) -> int:
    if any(word in name for word in ("炖", "焖", "卤", "煲", "汤")):
        return 70
    if any(word in name for word in ("烤", "红烧", "扣肉")):
        return 50
    if any(word in name for word in ("蒸", "煎", "炸")):
        return 30
    if len(steps) >= 8:
        return 35
    if len(steps) <= 3:
        return 15
    return 25


def infer_tags(
    name: str,
    ingredients: list[dict[str, Any]],
    time_minutes: int,
    steps: list[str],
) -> list[str]:
    joined = " ".join([name, *(item["name"] for item in ingredients)])
    tags: list[str] = []
    if time_minutes <= 20:
        tags.append("快手")
    if any(word in joined for word in ("辣椒", "花椒", "麻辣", "香辣", "剁椒")):
        tags.append("辣")
    if any(word in joined for word in PROTEIN_WORDS):
        tags.append("高蛋白")
    else:
        tags.append("素食")
    if any(word in joined for word in ("红烧", "酱", "蚝油", "下饭")):
        tags.append("下饭")
    if not any(word in joined for word in ("辣椒", "花椒", "剁椒")) and any(
        word in joined for word in ("蒸", "炖", "汤", "清炒")
    ):
        tags.append("清淡")
    if time_minutes <= 20 and len(steps) <= 6:
        tags.append("新手友好")
    return list(dict.fromkeys(tags))[:5]


def content_fingerprint(name: str, main_ingredients: list[dict[str, Any]]) -> str:
    core = "|".join(
        sorted(item["name"] for item in main_ingredients if item.get("name"))[:8]
    )
    return hashlib.sha256(f"{clean_dish_name(name)}::{core}".encode("utf-8")).hexdigest()


def quality_score(recipe: dict[str, Any]) -> tuple[float, list[str]]:
    score = 25.0
    issues: list[str] = []
    ingredients = recipe.get("ingredients", [])
    seasonings = recipe.get("seasonings", [])
    steps = recipe.get("steps", [])

    if len(ingredients) >= 3:
        score += 15
    elif len(ingredients) == 2:
        score += 10
    else:
        issues.append("主食材不足")
    if len(ingredients) + len(seasonings) >= 5:
        score += 10
    elif len(ingredients) + len(seasonings) >= 4:
        score += 5
    else:
        issues.append("配料信息偏少")
    all_items = [*ingredients, *seasonings]
    complete_amounts = sum(
        1
        for item in all_items
        if item.get("amount")
        and item["amount"] not in {"适量", "少许", "若干", "按口味", "按需"}
    )
    amount_ratio = complete_amounts / len(all_items) if all_items else 0
    if amount_ratio >= 0.7:
        score += 15
    elif amount_ratio >= 0.4:
        score += 10
    elif amount_ratio > 0:
        score += 5
    else:
        issues.append("用量信息不完整")

    if steps and min(len(step) for step in steps) >= 8:
        score += 15
    elif steps and all(len(step) >= 4 for step in steps):
        score += 10
    else:
        issues.append("步骤过短或缺失")
    if len(steps) >= 4:
        score += 10
    elif len(steps) >= 3:
        score += 7
    elif len(steps) == 2:
        score += 5
    if len(recipe.get("name", "")) >= 2:
        score += 5
    if recipe.get("reference_url"):
        score += 5
    if recipe.get("summary"):
        score += 5
    return min(score, 100.0), issues


def build_recipe(
    *,
    recipe_id: str,
    name: str,
    raw_ingredients: list[str],
    raw_steps: list[str],
    source_name: str,
    source_url: str,
    keywords: list[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    clean_name = clean_dish_name(name)
    ingredients: list[dict[str, Any]] = []
    seasonings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for raw in raw_ingredients:
        canonical, amount, note = split_ingredient(raw)
        if not canonical:
            continue
        section = section_for_ingredient(canonical)
        key = (section, canonical)
        if key in seen:
            continue
        seen.add(key)
        item = {"name": canonical, "amount": amount}
        if note:
            item["note"] = note
        (seasonings if section == "seasoning" else ingredients).append(item)

    steps = [clean_step(step) for step in raw_steps if clean_step(step)]
    steps = list(dict.fromkeys(steps))
    time_minutes = estimate_time(clean_name, steps)
    tags = infer_tags(clean_name, ingredients, time_minutes, steps)
    tags = list(dict.fromkeys([*tags, *(keywords or [])]))[:6]
    main_names = "、".join(item["name"] for item in ingredients[:4])
    summary = (
        f"{clean_name}的整理版做法，主要使用{main_names}，按家常火力分步完成。"
        if main_names
        else f"{clean_name}的整理版家常做法。"
    )
    difficulty = "简单" if len(steps) <= 5 and time_minutes <= 30 else "中等"
    if len(steps) >= 9 or time_minutes >= 70:
        difficulty = "进阶"

    recipe = {
        "id": recipe_id,
        "name": clean_name,
        "aliases": [],
        "icon": "🍲",
        "summary": summary,
        "cuisine": infer_cuisine(clean_name),
        "difficulty": difficulty,
        "time_minutes": time_minutes,
        "servings": 2,
        "tags": tags,
        "ingredients": ingredients,
        "seasonings": seasonings,
        "steps": steps,
        "tips": [
            "食材用量可按实际份量调整，首次制作建议保留原配方比例。",
            "肉类、蛋类和海鲜应彻底加热；来源页面可能包含更完整的个人做法说明。",
        ],
        "source": source_name,
        "reference_url": source_url,
    }
    score, issues = quality_score(recipe)
    recipe["quality_score"] = score
    return recipe, issues
