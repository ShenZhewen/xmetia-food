from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from recipe_repository import (  # noqa: E402
    catalog_variant_fields,
    normalized_dish_location,
    recipe_fingerprint,
)


class RecipeRepositoryTests(unittest.TestCase):
    def test_published_recipe_keeps_dish_and_rank(self) -> None:
        fields = catalog_variant_fields(
            {
                "id": "tomato-eggs-sweet",
                "dish_id": "tomato-eggs",
                "variant_key": "sweet",
                "variant_name": "江南甜口",
                "published_rank": 2,
                "approval_score": 90,
            },
            status="published",
        )

        self.assertEqual(fields["dish_id"], "tomato-eggs")
        self.assertEqual(fields["variant_key"], "sweet")
        self.assertEqual(fields["published_rank"], 2)
        self.assertEqual(fields["review_score"], 90)

    def test_published_recipe_rejects_rank_outside_one_to_four(self) -> None:
        with self.assertRaisesRegex(ValueError, "1 到 4"):
            catalog_variant_fields(
                {
                    "id": "extra",
                    "dish_id": "tomato-eggs",
                    "published_rank": 5,
                },
                status="published",
            )

    def test_unpublished_candidate_does_not_claim_a_published_rank(self) -> None:
        fields = catalog_variant_fields(
            {
                "id": "candidate",
                "dish_id": "tomato-eggs",
                "variant_key": "sweet",
                "published_rank": 2,
            },
            status="reviewed",
        )

        self.assertIsNone(fields["published_rank"])
        self.assertEqual(fields["variant_name"], "经典")

    def test_published_dish_requires_complete_location(self) -> None:
        with self.assertRaisesRegex(ValueError, "地域"):
            normalized_dish_location({}, required=True)

    def test_dish_location_is_normalized_for_storage(self) -> None:
        location = normalized_dish_location(
            {
                "location": {
                    "province": "四川",
                    "city": "成都",
                    "latitude": "30.5728",
                    "longitude": "104.0668",
                    "precision": "city",
                    "note": "按川味归档",
                }
            },
            required=True,
        )

        self.assertEqual(location["province"], "四川")
        self.assertEqual(location["city"], "成都")
        self.assertEqual(location["latitude"], 30.5728)
        self.assertEqual(location["longitude"], 104.0668)
        self.assertEqual(location["precision"], "city")

    def test_legacy_dish_location_defaults_country_to_china(self) -> None:
        location = normalized_dish_location(
            {
                "location": {
                    "province": "四川",
                    "city": "成都",
                    "latitude": 30.5728,
                    "longitude": 104.0668,
                    "precision": "city",
                }
            },
            required=True,
        )

        self.assertEqual(location["country"], "中国")

    def test_international_dish_location_preserves_country(self) -> None:
        location = normalized_dish_location(
            {
                "location": {
                    "country": "日本",
                    "province": "东京都",
                    "city": "东京",
                    "latitude": 35.6762,
                    "longitude": 139.6503,
                    "precision": "city",
                }
            },
            required=True,
        )

        self.assertEqual(location["country"], "日本")

    def test_two_flavor_variants_do_not_share_content_fingerprint(self) -> None:
        common = {
            "name": "番茄炒蛋",
            "ingredients": [
                {"name": "番茄", "amount": "2个"},
                {"name": "鸡蛋", "amount": "3个"},
            ],
        }
        savory = recipe_fingerprint(
            {
                **common,
                "variant_key": "savory",
                "seasonings": [{"name": "盐", "amount": "适量"}],
            }
        )
        sweet = recipe_fingerprint(
            {
                **common,
                "variant_key": "sweet",
                "seasonings": [{"name": "白糖", "amount": "1.5汤匙"}],
            }
        )

        self.assertNotEqual(savory, sweet)


if __name__ == "__main__":
    unittest.main()
