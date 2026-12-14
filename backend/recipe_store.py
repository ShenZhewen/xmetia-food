from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _prepare_recipe(
    recipe: dict[str, Any],
    metadata_by_recipe: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    prepared = dict(recipe)
    prepared.update(metadata_by_recipe.get(prepared["id"], {}))
    prepared["dish_id"] = prepared.get("dish_id") or prepared["id"]
    prepared["variant_key"] = prepared.get("variant_key") or "classic"
    prepared["variant_name"] = prepared.get("variant_name") or "经典"
    prepared["published_rank"] = prepared.get("published_rank")
    return prepared


def _group_variants(
    recipes: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for recipe in recipes:
        grouped.setdefault(recipe["dish_id"], []).append(recipe)

    primaries: list[dict[str, Any]] = []
    for dish_recipes in grouped.values():
        ranked = sorted(
            dish_recipes,
            key=lambda item: (
                item.get("published_rank") is None,
                item.get("published_rank") or 999,
                -float(item.get("approval_score") or item.get("quality_score") or 0),
                item["id"],
            ),
        )
        primary = ranked[0]
        dish_name = primary["name"]
        variant_summaries = [
            {
                "id": item["id"],
                "variant_key": item["variant_key"],
                "variant_name": item["variant_name"],
                "summary": item.get("summary", ""),
                "published_rank": item.get("published_rank"),
                "is_primary": item["id"] == primary["id"],
            }
            for item in ranked
        ]
        for item in dish_recipes:
            item["dish_name"] = dish_name
            item["variants"] = variant_summaries
            item["is_primary_variant"] = item["id"] == primary["id"]
        primaries.append(primary)

    by_id = {recipe["id"]: recipe for recipe in recipes}
    return primaries, by_id


class RecipeStore:
    def __init__(self, data_path: str | Path):
        self.data_path = Path(data_path)
        payload = json.loads(self.data_path.read_text(encoding="utf-8"))
        metadata = payload.get("dish_metadata", {})
        raw_recipes = [
            *payload["recipes"],
            *payload.get("additional_variants", []),
        ]
        self._set_recipes(
            [_prepare_recipe(recipe, metadata) for recipe in raw_recipes]
        )

    @classmethod
    def from_recipes(cls, recipes: list[dict[str, Any]]) -> "RecipeStore":
        store = cls.__new__(cls)
        store.data_path = None
        store._set_recipes([_prepare_recipe(recipe, {}) for recipe in recipes])
        return store

    def _set_recipes(self, recipes: list[dict[str, Any]]) -> None:
        self._variant_recipes = recipes
        self.recipes, self._by_id = _group_variants(recipes)

    def all(self) -> list[dict[str, Any]]:
        return list(self.recipes)

    def all_variants(self) -> list[dict[str, Any]]:
        return list(self._variant_recipes)

    def get(self, recipe_id: str) -> dict[str, Any] | None:
        return self._by_id.get(recipe_id)

    def search(
        self,
        query: str = "",
        tag: str = "",
        max_results: int | None = None,
    ) -> list[dict[str, Any]]:
        query = query.strip().lower()
        tag = tag.strip().lower()
        scored: list[tuple[int, dict[str, Any]]] = []

        for recipe in self.recipes:
            score = 0
            haystacks = [
                recipe["name"].lower(),
                *[alias.lower() for alias in recipe.get("aliases", [])],
                *[item["name"].lower() for item in recipe.get("ingredients", [])],
                *[value.lower() for value in recipe.get("tags", [])],
                *[
                    variant.get("variant_name", "").lower()
                    for variant in recipe.get("variants", [])
                ],
                recipe.get("cuisine", "").lower(),
            ]
            joined = " ".join(haystacks)

            if query:
                if query in recipe["name"].lower():
                    score += 100
                if any(query in alias.lower() for alias in recipe.get("aliases", [])):
                    score += 90
                for token in query.replace("，", " ").replace(",", " ").split():
                    if token and token in joined:
                        score += 20
                if all(char in joined for char in query if "\u4e00" <= char <= "\u9fff"):
                    score += 6

            if tag and tag in [value.lower() for value in recipe.get("tags", [])]:
                score += 40

            if not query and not tag:
                score = 1

            if score:
                scored.append((score, recipe))

        scored.sort(
            key=lambda item: (
                -item[0],
                item[1].get("time_minutes", 999),
                item[1]["name"],
            )
        )
        results = [recipe for _, recipe in scored]
        return results[:max_results] if max_results else results

    def matching_ingredients(self, ingredient_names: list[str]) -> list[tuple[dict[str, Any], int]]:
        matches: list[tuple[dict[str, Any], int]] = []
        wanted = {value.lower() for value in ingredient_names}
        for recipe in self.recipes:
            available = {item["name"].lower() for item in recipe.get("ingredients", [])}
            overlap = len(wanted & available)
            if overlap:
                matches.append((recipe, overlap))
        matches.sort(
            key=lambda item: (
                -item[1],
                item[0].get("time_minutes", 999),
                item[0]["name"],
            )
        )
        return matches

    def ingredient_catalog(self) -> set[str]:
        return {
            item["name"]
            for recipe in self.recipes
            for item in recipe.get("ingredients", [])
        }

    def stats(self) -> dict[str, Any]:
        cuisines: dict[str, int] = {}
        tags: dict[str, int] = {}
        ingredients: set[str] = set()
        precisions: dict[str, int] = {}
        locations: set[tuple[float, float]] = set()
        for recipe in self.recipes:
            cuisines[recipe["cuisine"]] = cuisines.get(recipe["cuisine"], 0) + 1
            for tag in recipe.get("tags", []):
                tags[tag] = tags.get(tag, 0) + 1
            ingredients.update(item["name"] for item in recipe.get("ingredients", []))
            location = recipe.get("location") or {}
            precision = location.get("precision")
            if precision and precision != "pending":
                precisions[precision] = precisions.get(precision, 0) + 1
                try:
                    locations.add(
                        (float(location["latitude"]), float(location["longitude"]))
                    )
                except (KeyError, TypeError, ValueError):
                    pass
        return {
            "recipe_count": len(self.recipes),
            "dish_count": len(self.recipes),
            "variant_count": len(self._variant_recipes),
            "cuisine_count": len(cuisines),
            "ingredient_count": len(ingredients),
            "location_count": sum(precisions.values()),
            "region_count": len(locations),
            "cuisines": cuisines,
            "geo_precisions": precisions,
            "tags": dict(sorted(tags.items(), key=lambda item: (-item[1], item[0]))),
        }

