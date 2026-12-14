from __future__ import annotations

from app.services.crawler_service import extract_schema_org_recipe
from app.services.qa_service import compute_overall_score, validate_qa_output


def test_validate_qa_output_catches_hallucinations() -> None:
    orig_steps = ["番茄切块。", "热锅炒蛋。"]

    # Wrong step count
    bad_count = validate_qa_output(orig_steps, {"steps": [{"instruction": "切 2 厘米块"}]})
    assert len(bad_count) == 1

    # Vague wording & missing digits & invalid heat
    bad_fields = validate_qa_output(
        orig_steps,
        {
            "steps": [
                {"instruction": "番茄切块炒熟即可", "heat": "超高火", "duration_seconds": [10, 20], "method": "炒"},
                {"instruction": "热锅翻炒 2 分钟", "heat": "大火", "duration_seconds": [5000, 9000], "method": "炒"},
            ]
        },
    )
    assert any("模糊表述" in i for i in bad_fields)
    assert any("火力档不合法" in i for i in bad_fields)
    assert any("超出常识区间" in i for i in bad_fields)

    # Valid structured output
    good = validate_qa_output(
        orig_steps,
        {
            "steps": [
                {
                    "instruction": "将番茄切成 3 厘米滚刀块备用",
                    "heat": None,
                    "duration_seconds": [60, 90],
                    "criterion": "块形均匀",
                    "method": "预处理",
                },
                {
                    "instruction": "热锅倒 15 毫升油，中火滑炒蛋液 40 秒至凝固成大块",
                    "heat": "中火",
                    "duration_seconds": [30, 50],
                    "criterion": "蛋液刚凝固表面微湿",
                    "method": "炒",
                },
            ]
        },
    )
    assert good == []
    assert compute_overall_score({"scores": {"clarity": 94, "completeness": 92, "safety": 96, "authenticity": 90}}, 4, 4) == 93.0


def test_extract_schema_org_recipe_from_html() -> None:
    html = """
    <html><head>
    <script type="application/ld+json">
    {"@context": "https://schema.org", "@type": "Recipe", "name": "清炒西兰花",
     "recipeIngredient": ["西兰花 1颗", "蒜 3瓣"],
     "recipeInstructions": [{"@type": "HowToStep", "text": "焯水 1 分钟"}, {"@type": "HowToStep", "text": "大火炒 2 分钟"}]}
    </script></head><body></body></html>
    """
    parsed = extract_schema_org_recipe(html)
    assert parsed is not None
    assert parsed["name"] == "清炒西兰花"
    assert len(parsed["recipeIngredient"]) == 2
