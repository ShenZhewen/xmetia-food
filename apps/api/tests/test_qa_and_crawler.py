from __future__ import annotations

import pytest

from app.services.crawler_service import (
    _split_ingredient_entry,
    extract_douguo_html_recipe,
    extract_schema_org_recipe,
)
from app.services.ingredient_catalog import find_missing_step_seasonings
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


def test_crawler_splits_compound_ingredients_and_catches_missing_step_seasonings() -> None:
    split = _split_ingredient_entry({"name": "葱姜蒜", "amount": "适量"})
    assert [x[0] for x in split] == ["小葱", "姜", "大蒜"]
    assert all(x[2] == "seasoning" for x in split)

    single = _split_ingredient_entry({"name": "螺蛳", "amount": "1斤"})
    assert single == [("螺蛳", "1斤", "main")]

    missing = find_missing_step_seasonings(
        ["大火爆炒螺蛳，加1调羹六月鲜酱油、3调羹料酒翻炒。"],
        ["螺蛳", "小葱", "姜", "大蒜"],
    )
    assert "生抽" in missing
    assert "料酒" in missing

    # QA validator must reject compound names, pure 适量, missing seasonings, and 全国流传
    qa_issues = validate_qa_output(
        ["大火爆炒螺蛳 2 分钟，加 15 毫升料酒。"],
        {
            "ingredients": [{"name": "螺蛳", "quantity": 500, "unit": "克", "amount_text": "500克"}],
            "seasonings": [{"name": "葱姜蒜", "quantity": None, "unit": None, "amount_text": "适量"}],
            "steps": [{"instruction": "大火爆炒螺蛳 2 分钟，加 15 毫升料酒至出香", "heat": "大火", "duration_seconds": [90, 150], "method": "炒"}],
            "region": {"province": "全国", "city": "全国流传", "latitude": 35.8, "longitude": 104.1},
        },
    )
    assert any("葱姜蒜" in i for i in qa_issues)
    assert any("适量" in i for i in qa_issues)
    assert any("料酒" in i for i in qa_issues)
    assert any("全国" in i for i in qa_issues)


def test_extract_douguo_html_keeps_name_and_amount_separated() -> None:
    html = """
    <html><body>
      <h1>酱爆螺蛳</h1>
      <table class="retamr">
        <tr>
          <td><span class="scname">螺蛳</span><span class="right scnum">1斤</span></td>
          <td><span class="scname">郫县豆瓣</span><span class="right scnum">2调羹</span></td>
        </tr>
      </table>
      <div class="stepcont"><div class="stepinfo"><p>步骤1</p>清洗螺蛳 10 分钟</div></div></div>
      <div class="stepcont"><div class="stepinfo"><p>步骤2</p>大火爆炒 3 分钟</div></div></div>
    </body></html>
    """
    parsed = extract_douguo_html_recipe(html, "https://www.douguo.com/cookbook/1.html")
    assert parsed is not None
    assert parsed["recipeIngredient"] == [
        {"name": "螺蛳", "amount": "1斤"},
        {"name": "郫县豆瓣", "amount": "2调羹"},
    ]


@pytest.mark.asyncio
async def test_multi_domain_scheduler_skips_cooling_site_and_runs_ready_sites() -> None:
    from app.core.redis_client import CacheAndRateLimitService
    from app.services.scheduler_service import MultiDomainCrawlScheduler, SourceProfile

    cache = CacheAndRateLimitService(None)
    sources = (
        SourceProfile("site_a", "a.example.cn", "https://a.example.cn/sm.xml", "/r/", delay_seconds=10),
        SourceProfile("site_b", "b.example.cn", "https://b.example.cn/sm.xml", "/r/", delay_seconds=5),
    )
    scheduler = MultiDomainCrawlScheduler(None, cache, sources=sources)

    # Mark site_a as cooling down -> only site_b should be ready (non-blocking)
    await scheduler.mark_domain_cooldown(sources[0])
    assert await scheduler.is_domain_ready(sources[0]) is False
    assert await scheduler.is_domain_ready(sources[1]) is True


def test_qa_rejects_parenthetical_ingredient_and_misclassified_drink() -> None:
    issues = validate_qa_output(
        ["用 200 毫升沸水冲泡玫瑰花 3 分钟。"],
        {
            "clean_name": "双色蜂蜜玫瑰茶",
            "cuisine": "家常菜",
            "ingredients": [{"name": "猪肉(肥三瘦七)", "quantity": 200, "unit": "克", "amount_text": "200克"}],
            "steps": [{"instruction": "用 200 毫升沸水冲泡玫瑰花 3 分钟至出香", "heat": None, "duration_seconds": [120, 240], "method": "其他"}],
        },
    )
    assert any("括号修饰语" in i for i in issues)
    assert any("饮品茶饮" in i for i in issues)


@pytest.mark.asyncio
async def test_scheduler_url_deduplication_and_title_cleaner() -> None:
    from app.core.redis_client import CacheAndRateLimitService
    from app.services.crawler_service import clean_recipe_title
    from app.services.scheduler_service import MultiDomainCrawlScheduler

    assert clean_recipe_title("【膳食】凉拌麻辣口条") == "凉拌麻辣口条"
    assert clean_recipe_title("早餐之青椒馄饨") == "青椒馄饨"

    cache = CacheAndRateLimitService(None)
    scheduler = MultiDomainCrawlScheduler(None, cache)
    batch1 = await scheduler.filter_unseen_urls("douguo", ["https://a/1", "https://a/2", "https://a/1"])
    assert batch1 == ["https://a/1", "https://a/2"]
    batch2 = await scheduler.filter_unseen_urls("douguo", ["https://a/2", "https://a/3"])
    assert batch2 == ["https://a/3"]


@pytest.mark.asyncio
async def test_expired_domestic_tunnel_auto_fails_over_to_direct_and_mihomo() -> None:
    from app.core.config import Settings
    from app.core.redis_client import CacheAndRateLimitService
    from app.services.crawler_service import CrawlerService

    cache = CacheAndRateLimitService(None)
    settings = Settings(
        crawl_proxy_domestic="http://expired:pass@124.236.71.226:16018",
        crawl_proxy_overseas="http://127.0.0.1:7890",
    )
    crawler = CrawlerService(None, cache, settings)  # type: ignore[arg-type]

    # Initially domestic uses tunnel -> direct -> Mihomo
    first = await crawler._get_proxy_candidates("www.douguo.com")
    assert first == ["http://expired:pass@124.236.71.226:16018", None, "http://127.0.0.1:7890"]

    # After 2 tunnel errors (e.g. expired 407/502), auto-skip expired tunnel immediately
    await crawler._mark_domestic_tunnel_failure()
    await crawler._mark_domestic_tunnel_failure()
    after = await crawler._get_proxy_candidates("www.douguo.com")
    assert after == [None, "http://127.0.0.1:7890"]

    # Overseas always uses permanent Mihomo proxy
    assert await crawler._get_proxy_candidates("thewoksoflife.com") == ["http://127.0.0.1:7890"]


def test_parse_howtocook_markdown_extracts_ingredients_steps_and_cover() -> None:
    from scripts.import_howtocook import parse_howtocook_markdown

    sample = """# 可乐鸡翅的做法

一道香甜软嫩的家常硬菜。
![成品](./cola-wings.jpg)

## 必备原料和工具
- 鸡翅中 500g
- 可乐 330ml
- 生抽 15ml
- 姜 10g

## 操作
1. 鸡翅正反面划 2 刀，冷水下锅焯水 3 分钟。
2. 热锅煎至两面金黄，倒入 330ml 可乐与 15ml 生抽中小火焖 15 分钟。
"""
    parsed = parse_howtocook_markdown(sample, "meat_dish")
    assert parsed is not None
    assert parsed["name"] == "可乐鸡翅"
    assert parsed["cover_rel"] == "./cola-wings.jpg"
    assert len(parsed["raw_ingredients"]) == 4
    assert len(parsed["steps"]) == 2
