from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.recipe import Ingredient


@dataclass(frozen=True)
class BaseIngredientSpec:
    canonical_name: str
    category: str
    aliases: tuple[str, ...]
    reference_guide: str


# Compound ingredient names that MUST be split into individual standard ingredients
COMPOUND_INGREDIENT_SPLITS: dict[str, tuple[str, ...]] = {
    "葱姜蒜": ("小葱", "姜", "大蒜"),
    "葱姜": ("小葱", "姜"),
    "姜蒜": ("姜", "大蒜"),
    "葱蒜": ("小葱", "大蒜"),
    "葱姜蒜末": ("小葱", "姜", "大蒜"),
    "油盐": ("食用油", "盐"),
    "盐糖": ("盐", "白糖"),
    "生抽老抽": ("生抽", "老抽"),
    "花椒干辣椒": ("花椒", "干辣椒"),
    "干辣椒花椒": ("干辣椒", "花椒"),
}

BASE_INGREDIENT_CATALOG: tuple[BaseIngredientSpec, ...] = (
    # 香辛料
    BaseIngredientSpec("小葱", "香辛料", ("葱", "香葱", "葱花", "青葱"), "1根约15克；1把葱花约10克"),
    BaseIngredientSpec("大葱", "香辛料", ("京葱", "葱白", "葱段"), "1段(约5厘米)约25克"),
    BaseIngredientSpec("姜", "香辛料", ("生姜", "老姜", "姜片", "姜丝", "姜末"), "1片(硬币厚度)约3克；1小块(拇指大)约15克"),
    BaseIngredientSpec("大蒜", "香辛料", ("蒜", "蒜瓣", "蒜末", "蒜片"), "1瓣中等蒜约5克"),
    BaseIngredientSpec("干辣椒", "香辛料", ("干红辣椒", "二荆条干辣椒"), "1个约1.5克；1小把约10克"),
    BaseIngredientSpec("小米辣", "香辛料", ("朝天椒", "红椒", "小米椒"), "1根约4克"),
    BaseIngredientSpec("花椒", "香辛料", ("红花椒", "青花椒", "麻椒"), "1小撮约2克；1茶匙约3克"),
    BaseIngredientSpec("八角", "香辛料", ("大料",), "1颗约2克"),
    BaseIngredientSpec("桂皮", "香辛料", ("肉桂",), "1小段(约5厘米)约4克"),
    BaseIngredientSpec("香叶", "香辛料", ("月桂叶",), "1片约0.5克"),
    BaseIngredientSpec("香菜", "香辛料", ("芫荽",), "1小把约15克"),
    # 调味酱汁与油脂
    BaseIngredientSpec("盐", "调味", ("食盐", "细盐", "精盐"), "1茶匙约5克；半个500ml矿泉水瓶盖平铺约3克"),
    BaseIngredientSpec("白糖", "调味", ("白砂糖", "绵白糖", "糖"), "1茶匙约4克；1瓷勺约12克"),
    BaseIngredientSpec("冰糖", "调味", ("黄冰糖", "老冰糖"), "1小块(花生大小)约5克"),
    BaseIngredientSpec("生抽", "调味", ("酱油", "六月鲜酱油", "味极鲜", "海鲜酱油"), "1瓷勺约15毫升；1个500ml矿泉水瓶盖约7毫升"),
    BaseIngredientSpec("老抽", "调味", ("红烧酱油",), "1茶匙约5毫升；1个500ml矿泉水瓶盖约7毫升"),
    BaseIngredientSpec("料酒", "调味", ("黄酒", "花雕酒", "厨用料酒"), "1瓷勺约15毫升；2个500ml矿泉水瓶盖约15毫升"),
    BaseIngredientSpec("香醋", "调味", ("陈醋", "米醋", "镇江香醋", "醋"), "1瓷勺约15毫升；2个500ml矿泉水瓶盖约15毫升"),
    BaseIngredientSpec("蚝油", "调味", ("耗油",), "1瓷勺约15克（约挤2下）"),
    BaseIngredientSpec("郫县豆瓣酱", "调味", ("郫县豆瓣", "豆瓣酱", "红油豆瓣酱"), "1瓷勺(调羹)约15克"),
    BaseIngredientSpec("黄豆酱", "调味", ("甜面酱", "豆瓣酱"), "1瓷勺约15克"),
    BaseIngredientSpec("食用油", "调味", ("植物油", "花生油", "菜籽油", "玉米油", "油"), "1瓷勺约15毫升；2个500ml矿泉水瓶盖约15毫升"),
    BaseIngredientSpec("香油", "调味", ("芝麻油", "麻油"), "1茶匙约5毫升；半个矿泉水瓶盖约3.5毫升"),
    BaseIngredientSpec("淀粉", "调味", ("玉米淀粉", "红薯淀粉", "生粉", "水淀粉"), "1茶匙约5克；1瓷勺约10克"),
    BaseIngredientSpec("白胡椒粉", "调味", ("胡椒粉", "黑胡椒粉"), "1小撮约1克；半茶匙约2克"),
    BaseIngredientSpec("鸡精", "调味", ("鸡粉", "味精", "松鲜鲜"), "半茶匙约2克"),
    BaseIngredientSpec("清水", "调味", ("水", "温水", "开水", "冷水"), "1饭碗约250毫升；半瓶500ml矿泉水约250毫升"),
    # 常见主料（肉禽蛋水产蔬菜豆制品）
    BaseIngredientSpec("鸡蛋", "肉禽蛋", ("土鸡蛋", "蛋"), "1个中等鸡蛋约55克"),
    BaseIngredientSpec("鸡腿肉", "肉禽蛋", ("琵琶腿", "鸡腿"), "1个去骨鸡腿约180克"),
    BaseIngredientSpec("鸡胸肉", "肉禽蛋", ("鸡脯肉",), "1整块约220克"),
    BaseIngredientSpec("猪肉末", "肉禽蛋", ("肉末", "肉馅", "猪肉馅"), "1小碗约150克"),
    BaseIngredientSpec("五花肉", "肉禽蛋", ("带皮五花肉",), "1条约350克"),
    BaseIngredientSpec("猪排骨", "肉禽蛋", ("排骨", "肋排"), "1斤约500克"),
    BaseIngredientSpec("牛腩", "肉禽蛋", ("牛肉",), "1斤约500克"),
    BaseIngredientSpec("螺蛳", "水产海鲜", ("田螺", "石螺"), "1斤约500克"),
    BaseIngredientSpec("虾仁", "水产海鲜", ("青虾仁", "基围虾"), "10只大虾仁约150克"),
    BaseIngredientSpec("鲈鱼", "水产海鲜", ("海鲈鱼",), "1条约600克"),
    BaseIngredientSpec("番茄", "蔬菜菌菇", ("西红柿",), "1个中等番茄约180克（约拳头大）"),
    BaseIngredientSpec("黄瓜", "蔬菜菌菇", ("青瓜",), "1根约200克"),
    BaseIngredientSpec("土豆", "蔬菜菌菇", ("马铃薯",), "1个中等土豆约200克"),
    BaseIngredientSpec("西兰花", "蔬菜菌菇", ("绿花菜",), "1颗约350克"),
    BaseIngredientSpec("豆腐", "豆制品", ("嫩豆腐", "老豆腐", "北豆腐", "南豆腐"), "1盒约400克"),
    BaseIngredientSpec("花生米", "干货坚果", ("生花生", "熟花生"), "1小把约30克"),
)

_ALIAS_TO_CANONICAL: dict[str, BaseIngredientSpec] = {}
for _spec in BASE_INGREDIENT_CATALOG:
    _ALIAS_TO_CANONICAL[_spec.canonical_name] = _spec
    for _alias in _spec.aliases:
        _ALIAS_TO_CANONICAL[_alias] = _spec


def strip_ingredient_modifiers(raw_name: str) -> tuple[str, str | None]:
    """Strip parenthetical modifiers like '猪肉(肥三瘦七)' -> ('猪肉', '肥三瘦七')."""
    text = raw_name.strip()
    m = re.search(r"[（(]([^）)]+)[）)]", text)
    if not m:
        return text, None
    modifier = m.group(1).strip()
    cleaned = re.sub(r"\s*[（(][^）)]+[）)]\s*", "", text).strip()
    return cleaned or text, modifier or None


def lookup_ingredient_spec(name: str) -> BaseIngredientSpec | None:
    clean, _ = strip_ingredient_modifiers(name)
    if clean in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[clean]
    for alias, spec in _ALIAS_TO_CANONICAL.items():
        if alias in clean and len(alias) >= 2:
            return spec
    return None


def find_missing_step_seasonings(
    step_texts: list[str],
    listed_ingredient_names: list[str],
) -> list[str]:
    """Detect core seasonings mentioned in steps but omitted from the prep list."""
    combined_steps = " ".join(step_texts)
    listed_set = set(listed_ingredient_names)
    for name in listed_ingredient_names:
        spec = lookup_ingredient_spec(name)
        if spec:
            listed_set.add(spec.canonical_name)
            listed_set.update(spec.aliases)

    check_terms = (
        ("生抽", ("生抽", "酱油", "六月鲜", "味极鲜")),
        ("老抽", ("老抽",)),
        ("料酒", ("料酒", "黄酒", "花雕酒")),
        ("香醋", ("香醋", "陈醋", "米醋")),
        ("蚝油", ("蚝油",)),
        ("郫县豆瓣酱", ("豆瓣酱", "郫县豆瓣")),
        ("白糖", ("白糖", "砂糖", "冰糖")),
        ("淀粉", ("淀粉", "生粉", "水淀粉")),
    )
    missing: list[str] = []
    for canonical, keywords in check_terms:
        if any(kw in combined_steps for kw in keywords) and not (
            canonical in listed_set or any(kw in listed_set for kw in keywords)
        ):
            missing.append(canonical)
    return missing


async def seed_base_ingredients(db: AsyncSession) -> int:
    """Ensure the canonical base ingredient catalog exists in PostgreSQL."""
    created = 0
    for spec in BASE_INGREDIENT_CATALOG:
        existing = (
            await db.execute(
                select(Ingredient).where(Ingredient.canonical_name == spec.canonical_name)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                Ingredient(
                    canonical_name=spec.canonical_name,
                    category=spec.category,
                    aliases=list(spec.aliases),
                    nutrition_per_100g={"household_reference": spec.reference_guide},
                )
            )
            created += 1
        else:
            existing.category = spec.category
            existing.aliases = list(spec.aliases)
            meta = dict(existing.nutrition_per_100g or {})
            meta["household_reference"] = spec.reference_guide
            existing.nutrition_per_100g = meta
    await db.commit()
    return created
