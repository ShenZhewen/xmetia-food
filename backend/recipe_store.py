from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class RecipeStore:
    def __init__(self, data_path: str | Path):
        self.data_path = Path(data_path)
        payload = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.recipes: list[dict[str, Any]] = payload["recipes"]
        self._by_id = {recipe["id"]: recipe for recipe in self.recipes}

    @classmethod
    def from_recipes(cls, recipes: list[dict[str, Any]]) -> "RecipeStore":
        store = cls.__new__(cls)
        store.data_path = None
        store.recipes = list(recipes)
        store._by_id = {recipe["id"]: recipe for recipe in store.recipes}
        return store

    def all(self) -> list[dict[str, Any]]:
        return list(self.recipes)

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
        for recipe in self.recipes:
            cuisines[recipe["cuisine"]] = cuisines.get(recipe["cuisine"], 0) + 1
            for tag in recipe.get("tags", []):
                tags[tag] = tags.get(tag, 0) + 1
            ingredients.update(item["name"] for item in recipe.get("ingredients", []))
        return {
            "recipe_count": len(self.recipes),
            "cuisine_count": len(cuisines),
            "ingredient_count": len(ingredients),
            "cuisines": cuisines,
            "tags": dict(sorted(tags.items(), key=lambda item: (-item[1], item[0]))),
        }

