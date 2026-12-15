from __future__ import annotations

from app.services.region_catalog import normalize_region


def test_normalize_region_dedupes_cultural_and_province_names() -> None:
    sh1 = normalize_region("江南", "上海", 31.23, 121.47)
    sh2 = normalize_region("上海", "上海", 31.23, 121.47)
    assert sh1.country == "中国"
    assert sh1.province == "上海市"
    assert sh1.city == "上海"
    assert sh1.cultural_region == "江南"
    assert sh2.province == "上海市"
    assert sh2.city == "上海"

    sz1 = normalize_region("江南", "苏州", 31.3, 120.62)
    sz2 = normalize_region("江苏", "苏州市", 31.3, 120.62)
    assert sz1.province == sz2.province == "江苏省"
    assert sz1.city == sz2.city == "苏州"

    it1 = normalize_region("艾米利亚-罗马涅", "波隆那", 44.4949, 11.3426)
    it2 = normalize_region("艾米利亚-罗马涅", "博洛尼亚", 44.4949, 11.3426)
    assert it1.country == it2.country == "意大利"
    assert it1.city == it2.city == "博洛尼亚"
    assert not it1.is_china
