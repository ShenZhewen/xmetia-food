from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable


STAGE_DEFINITIONS = (
    ("prep", "备菜", 25),
    ("heat", "火候", 30),
    ("season", "调味", 25),
    ("plate", "出餐", 20),
)
STAGE_POINTS = {stage_id: points for stage_id, _, points in STAGE_DEFINITIONS}
ALLOWED_STATUSES = {"draft", "reviewed", "published", "archived"}
ALLOWED_TASK_KINDS = {"choice", "sort", "hold", "timing"}
ALLOWED_DIFFICULTIES = {"简单", "中等", "进阶"}


def _required_text(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{label}不能为空")
    return text


def _integer(value: Any, label: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{label}必须是整数")
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label}必须是整数") from error
    if number < minimum:
        raise ValueError(f"{label}不能小于 {minimum}")
    return number


def _validate_task(task: dict[str, Any], level_key: str) -> None:
    task_id = _required_text(task.get("id"), f"{level_key} 的任务 ID")
    _required_text(task.get("prompt"), f"{task_id} 的提示")
    kind = str(task.get("kind") or "").strip()
    if kind not in ALLOWED_TASK_KINDS:
        raise ValueError(f"{task_id} 的操作类型无效")
    _required_text(task.get("explanation"), f"{task_id} 的解释")

    if kind == "choice":
        options = task.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= 6:
            raise ValueError(f"{task_id} 需要 2 到 6 个选项")
        option_ids = [_required_text(item.get("id"), f"{task_id} 的选项") for item in options]
        if len(set(option_ids)) != len(option_ids):
            raise ValueError(f"{task_id} 的选项 ID 不能重复")
        correct = _required_text(task.get("correct_option"), f"{task_id} 的正确答案")
        if correct not in option_ids:
            raise ValueError(f"{task_id} 的正确答案不在选项中")
        for item in options:
            _required_text(item.get("label"), f"{task_id} 的选项文字")

    elif kind == "sort":
        items = task.get("items")
        if not isinstance(items, list) or not 2 <= len(items) <= 6:
            raise ValueError(f"{task_id} 需要 2 到 6 张排序卡片")
        item_ids = [_required_text(item.get("id"), f"{task_id} 的卡片") for item in items]
        if len(set(item_ids)) != len(item_ids):
            raise ValueError(f"{task_id} 的卡片 ID 不能重复")
        order = task.get("correct_order")
        if (
            not isinstance(order, list)
            or len(order) != len(item_ids)
            or set(order) != set(item_ids)
        ):
            raise ValueError(f"{task_id} 的正确顺序无效")
        for item in items:
            _required_text(item.get("label"), f"{task_id} 的卡片文字")

    elif kind == "hold":
        duration = _integer(task.get("duration_ms"), f"{task_id} 的按住时长", minimum=600)
        if duration > 5000:
            raise ValueError(f"{task_id} 的按住时长不能超过 5000 毫秒")
        _required_text(task.get("hold_label"), f"{task_id} 的按住按钮文字")

    elif kind == "timing":
        perfect = _integer(task.get("perfect_ms"), f"{task_id} 的完美窗口")
        okay = _integer(task.get("ok_ms"), f"{task_id} 的合格窗口")
        limit = _integer(task.get("limit_ms"), f"{task_id} 的计时上限")
        if not perfect < okay < limit:
            raise ValueError(f"{task_id} 的时机窗口必须满足 perfect < ok < limit")
        _required_text(task.get("action_label"), f"{task_id} 的时机按钮文字")


def validate_level(level: dict[str, Any]) -> None:
    level_key = _required_text(level.get("level_key"), "关卡 key")
    _required_text(level.get("recipe_id"), f"{level_key} 的菜谱 ID")
    _integer(level.get("version"), f"{level_key} 的版本")
    status = str(level.get("status") or "").strip()
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"{level_key} 的状态无效")
    _required_text(level.get("title"), f"{level_key} 的标题")
    _required_text(level.get("subtitle"), f"{level_key} 的做法名称")
    if level.get("difficulty") not in ALLOWED_DIFFICULTIES:
        raise ValueError(f"{level_key} 的难度无效")
    _integer(level.get("estimated_seconds"), f"{level_key} 的预计时长")

    if status == "published":
        _required_text(level.get("reviewed_by"), f"{level_key} 的审核人")
        _required_text(level.get("review_notes"), f"{level_key} 的审核说明")

    stages = level.get("stages")
    if not isinstance(stages, list) or len(stages) != len(STAGE_DEFINITIONS):
        raise ValueError(f"{level_key} 必须包含备菜、火候、调味、出餐四个阶段")

    all_task_ids: set[str] = set()
    for index, (expected_id, expected_name, expected_points) in enumerate(
        STAGE_DEFINITIONS
    ):
        stage = stages[index]
        stage_id = str(stage.get("id") or "").strip()
        if stage_id != expected_id or stage.get("name") != expected_name:
            raise ValueError(f"{level_key} 的阶段顺序必须为备菜、火候、调味、出餐")
        if stage.get("points") != expected_points:
            raise ValueError(
                f"{level_key} 的{expected_name}阶段应为 {expected_points} 分"
            )
        _required_text(stage.get("improvement"), f"{level_key} {expected_name} 的改进建议")
        tasks = stage.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            raise ValueError(f"{level_key} 的{expected_name}阶段至少需要一个任务")
        for task in tasks:
            _validate_task(task, level_key)
            task_id = str(task["id"])
            if task_id in all_task_ids:
                raise ValueError(f"{level_key} 的任务 ID 重复: {task_id}")
            all_task_ids.add(task_id)

    if not 9 <= len(all_task_ids) <= 11:
        raise ValueError(f"{level_key} 必须包含 9 到 11 个关卡操作")


def validate_level_catalog(levels: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    catalog = list(levels)
    seen_keys: set[tuple[str, int]] = set()
    published_recipes: dict[str, str] = {}
    for level in catalog:
        key = (str(level.get("level_key") or ""), int(level.get("version") or 0))
        if key in seen_keys:
            raise ValueError(f"关卡版本重复: {key[0]} v{key[1]}")
        seen_keys.add(key)
        if level.get("status") == "published":
            recipe_id = str(level.get("recipe_id") or "").strip()
            if recipe_id in published_recipes:
                raise ValueError(
                    f"具体做法 {recipe_id} 只能有一个已发布关卡"
                )
            published_recipes[recipe_id] = str(level.get("level_key") or "")
    for level in catalog:
        validate_level(level)
    return catalog


def load_level_catalog(data_path: str | Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(data_path).read_text(encoding="utf-8"))
    raw_levels = payload.get("levels") if isinstance(payload, dict) else payload
    if not isinstance(raw_levels, list):
        raise ValueError("关卡数据格式无效")
    return validate_level_catalog(raw_levels)


def visible_levels(
    levels: Iterable[dict[str, Any]],
    published_recipe_ids: Iterable[str],
) -> list[dict[str, Any]]:
    published = set(published_recipe_ids)
    return [
        level
        for level in levels
        if level.get("status") == "published"
        and str(level.get("recipe_id") or "") in published
    ]
