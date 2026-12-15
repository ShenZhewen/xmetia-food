"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Clock,
  Flame,
  MapPin,
  Search,
  Sparkles,
  Utensils,
  X,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import type {
  MapCityBubble,
  MapDishesResponse,
  MapOverviewResponse,
} from "@/lib/types";

const FlavorAtlasChart = dynamic(
  () =>
    import("@/components/FlavorAtlasChart").then((m) => m.FlavorAtlasChart),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-[55vh] min-h-[420px] w-full items-center justify-center rounded-2xl border border-[#d6ded8] bg-[#f4f0e6] lg:h-[calc(100vh-225px)] lg:min-h-[560px]">
        <span className="text-sm text-ink-muted">正在初始化交互式风味地图…</span>
      </div>
    ),
  },
);

type QuickFilterKey =
  | "all"
  | "家常菜"
  | "川菜"
  | "粤菜"
  | "甜品烘焙"
  | "汤羹粥品"
  | "面点小吃"
  | "fast30"
  | "top85";

const QUICK_FILTERS: Array<{
  key: QuickFilterKey;
  label: string;
  cuisine?: string;
  maxMinutes?: number;
  minScore?: number;
}> = [
  { key: "all", label: "全部风味" },
  { key: "家常菜", label: "家常菜", cuisine: "家常菜" },
  { key: "川菜", label: "川菜", cuisine: "川菜" },
  { key: "粤菜", label: "粤菜", cuisine: "粤菜" },
  { key: "甜品烘焙", label: "甜品烘焙", cuisine: "甜品烘焙" },
  { key: "汤羹粥品", label: "汤羹粥品", cuisine: "汤羹粥品" },
  { key: "面点小吃", label: "面点小吃", cuisine: "面点小吃" },
  { key: "fast30", label: "30分钟快手", maxMinutes: 30 },
  { key: "top85", label: "85+ 高分精选", minScore: 85 },
];

export default function FlavorMapPage() {
  const [scope, setScope] = useState<"china" | "world">("china");
  const [quickFilter, setQuickFilter] = useState<QuickFilterKey>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [searchFocused, setSearchFocused] = useState(false);

  const [selectedRegion, setSelectedRegion] = useState<string>("");
  const [selectedCity, setSelectedCity] = useState<string>("");
  const [sort, setSort] = useState<"score" | "time" | "variants">("score");
  const [page, setPage] = useState(1);

  const [overview, setOverview] = useState<MapOverviewResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState(false);

  const [dishesData, setDishesData] = useState<MapDishesResponse | null>(null);
  const [dishesLoading, setDishesLoading] = useState(true);

  const dishPanelRef = useRef<HTMLDivElement | null>(null);

  // Debounce search query
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 260);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const activeFilterConfig = useMemo(
    () => QUICK_FILTERS.find((f) => f.key === quickFilter) || QUICK_FILTERS[0],
    [quickFilter],
  );

  // Fetch lightweight map overview (choropleth + deduped city bubbles)
  useEffect(() => {
    let cancelled = false;
    setOverviewLoading(true);
    const params = new URLSearchParams({ scope });
    if (activeFilterConfig.cuisine) params.set("cuisine", activeFilterConfig.cuisine);
    if (activeFilterConfig.maxMinutes) {
      params.set("max_minutes", String(activeFilterConfig.maxMinutes));
    }
    if (activeFilterConfig.minScore) {
      params.set("min_score", String(activeFilterConfig.minScore));
    }
    if (debouncedQuery) params.set("q", debouncedQuery);

    apiFetch<MapOverviewResponse>(`/map/overview?${params.toString()}`)
      .then((res) => {
        if (cancelled) return;
        setOverview(res);
        setOverviewError(false);
      })
      .catch(() => {
        if (!cancelled) setOverviewError(true);
      })
      .finally(() => {
        if (!cancelled) setOverviewLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeFilterConfig, debouncedQuery, scope]);

  // Fetch paginated dishes with real cover photos for current selection
  useEffect(() => {
    let cancelled = false;
    setDishesLoading(true);
    const params = new URLSearchParams({
      scope,
      sort,
      page: String(page),
      page_size: "12",
    });
    if (selectedRegion) {
      if (scope === "china") {
        params.set("province", selectedRegion);
      } else {
        params.set("country", selectedRegion);
      }
    }
    if (selectedCity) params.set("city", selectedCity);
    if (activeFilterConfig.cuisine) params.set("cuisine", activeFilterConfig.cuisine);
    if (activeFilterConfig.maxMinutes) {
      params.set("max_minutes", String(activeFilterConfig.maxMinutes));
    }
    if (activeFilterConfig.minScore) {
      params.set("min_score", String(activeFilterConfig.minScore));
    }
    if (debouncedQuery) params.set("q", debouncedQuery);

    apiFetch<MapDishesResponse>(`/map/dishes?${params.toString()}`)
      .then((res) => {
        if (!cancelled) setDishesData(res);
      })
      .catch(() => {
        if (!cancelled) setDishesData(null);
      })
      .finally(() => {
        if (!cancelled) setDishesLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [
    activeFilterConfig,
    debouncedQuery,
    page,
    scope,
    selectedCity,
    selectedRegion,
    sort,
  ]);

  const handleScopeChange = useCallback((nextScope: "china" | "world") => {
    setScope(nextScope);
    setSelectedRegion("");
    setSelectedCity("");
    setPage(1);
  }, []);

  const handleSelectRegion = useCallback((regionName: string) => {
    setSelectedRegion(regionName);
    setSelectedCity("");
    setPage(1);
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      setTimeout(() => {
        dishPanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 150);
    }
  }, []);

  const handleSelectCity = useCallback(
    (city: MapCityBubble) => {
      setSelectedRegion(scope === "china" ? city.province : city.country);
      setSelectedCity(city.city);
      setPage(1);
      if (typeof window !== "undefined" && window.innerWidth < 1024) {
        setTimeout(() => {
          dishPanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 150);
      }
    },
    [scope],
  );

  const handleResetSelection = useCallback(() => {
    setSelectedRegion("");
    setSelectedCity("");
    setPage(1);
  }, []);

  // Cities inside currently drilled-down province/country (for crisp sub-tabs)
  const regionCities = useMemo(() => {
    if (!overview || !selectedRegion) return [];
    return overview.cities
      .filter((c) =>
        scope === "china" ? c.province === selectedRegion : c.country === selectedRegion,
      )
      .slice(0, 12);
  }, [overview, scope, selectedRegion]);

  // Quick jump suggestions when typing in search box
  const searchSuggestions = useMemo(() => {
    if (!overview || !searchInput.trim()) return [];
    const kw = searchInput.trim().toLowerCase();
    const matchedRegions = overview.regions
      .filter((r) => r.name.toLowerCase().includes(kw))
      .slice(0, 4)
      .map((r) => ({
        kind: "region" as const,
        label: r.name,
        sub: `${r.dish_count} 道菜 · ${r.city_count} 城`,
        region: r.name,
        cityObj: null as MapCityBubble | null,
      }));
    const matchedCities = overview.cities
      .filter(
        (c) =>
          c.city.toLowerCase().includes(kw) ||
          c.province.toLowerCase().includes(kw) ||
          c.cultural_tags.some((t) => t.toLowerCase().includes(kw)),
      )
      .slice(0, 5)
      .map((c) => ({
        kind: "city" as const,
        label: c.province && c.province !== c.city ? `${c.province} · ${c.city}` : c.city,
        sub: `${c.dish_count} 道菜`,
        region: scope === "china" ? c.province : c.country,
        cityObj: c,
      }));
    return [...matchedRegions, ...matchedCities].slice(0, 6);
  }, [overview, scope, searchInput]);

  const totalPages = dishesData
    ? Math.max(1, Math.ceil(dishesData.total / dishesData.page_size))
    : 1;

  return (
    <div className="space-y-4">
      {/* Header & Top Exploration Controls */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.2em] text-forest">
            FLAVOR ATLAS · 交互式风味图鉴
          </p>
          <h1 className="mt-0.5 font-serif text-2xl font-bold text-ink sm:text-3xl">
            中国与世界风味地图
          </h1>
          <p className="mt-1 text-xs text-ink-muted sm:text-sm">
            按省域热力探索地道菜系，点击任意省份下钻至城市风味节点，实时联动筛选与实拍菜谱。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-3 rounded-xl border border-[#dce4dd] bg-paper-card px-3.5 py-2 text-xs text-ink-muted shadow-soft">
            <span>
              入图{" "}
              <strong className="font-semibold text-forest">
                {overview?.total_dishes ?? "—"}
              </strong>{" "}
              道菜
            </span>
            <span className="h-3 w-px bg-[#dce4dd]" />
            <span>
              <strong className="font-semibold text-ink">
                {overview?.total_regions ?? "—"}
              </strong>{" "}
              {scope === "china" ? "省区" : "国家"}
            </span>
            <span className="h-3 w-px bg-[#dce4dd]" />
            <span>
              <strong className="font-semibold text-terracotta">
                {overview?.total_cities ?? "—"}
              </strong>{" "}
              风味城市
            </span>
          </div>

          <div
            className="inline-flex rounded-full border border-[#d6ded8] bg-paper-warm p-1"
            role="group"
            aria-label="地图范围"
          >
            <button
              type="button"
              aria-pressed={scope === "china"}
              onClick={() => handleScopeChange("china")}
              className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
                scope === "china"
                  ? "bg-forest text-paper shadow-soft"
                  : "text-ink-muted hover:text-ink"
              }`}
            >
              中国省域
            </button>
            <button
              type="button"
              aria-pressed={scope === "world"}
              onClick={() => handleScopeChange("world")}
              className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
                scope === "world"
                  ? "bg-forest text-paper shadow-soft"
                  : "text-ink-muted hover:text-ink"
              }`}
            >
              世界风味
            </button>
          </div>
        </div>
      </div>

      {/* Search & Live Heatmap Filter Bar */}
      <div className="paper-card flex flex-col gap-3 p-3.5 lg:flex-row lg:items-center lg:justify-between">
        {/* Global Jump Search */}
        <div className="relative w-full lg:w-72 lg:shrink-0">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
          <input
            type="text"
            value={searchInput}
            onFocus={() => setSearchFocused(true)}
            onBlur={() => setTimeout(() => setSearchFocused(false), 180)}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="搜省份、城市或菜名（如 四川 / 杭州 / 宫保鸡丁）"
            className="w-full rounded-xl border border-[#d6ded8] bg-paper py-2 pl-9 pr-8 text-xs text-ink outline-none transition placeholder:text-ink-muted/70 focus:border-forest"
          />
          {searchInput && (
            <button
              type="button"
              aria-label="清空搜索"
              onClick={() => {
                setSearchInput("");
                setDebouncedQuery("");
              }}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}

          {searchFocused && searchSuggestions.length > 0 && (
            <div className="absolute left-0 right-0 top-full z-30 mt-1.5 overflow-hidden rounded-xl border border-[#d6ded8] bg-[#fcfaf5] py-1 shadow-lg">
              <div className="px-3 py-1 text-[10px] font-medium tracking-wider text-ink-muted">
                直达地域定位
              </div>
              {searchSuggestions.map((item, idx) => (
                <button
                  key={`${item.kind}-${item.label}-${idx}`}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    if (item.cityObj) {
                      handleSelectCity(item.cityObj);
                    } else {
                      handleSelectRegion(item.region);
                    }
                    setSearchInput("");
                    setDebouncedQuery("");
                    setSearchFocused(false);
                  }}
                  className="flex w-full items-center justify-between px-3 py-2 text-left text-xs transition hover:bg-forest-mist/70"
                >
                  <span className="flex items-center gap-1.5 font-medium text-ink">
                    <MapPin className="h-3.5 w-3.5 text-terracotta" />
                    {item.label}
                  </span>
                  <span className="text-[11px] text-ink-muted">{item.sub}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Live Heatmap Quick Filter Pills */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 lg:pb-0">
          {QUICK_FILTERS.map((f) => {
            const active = quickFilter === f.key;
            return (
              <button
                key={f.key}
                type="button"
                onClick={() => {
                  setQuickFilter(f.key);
                  setPage(1);
                }}
                className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium transition ${
                  active
                    ? "bg-forest text-paper shadow-soft"
                    : "border border-[#e2e7e3] bg-paper text-ink-muted hover:border-forest/40 hover:text-ink"
                }`}
              >
                {f.key === "top85" && <Sparkles className="mr-1 inline h-3 w-3" />}
                {f.key === "fast30" && <Clock className="mr-1 inline h-3 w-3" />}
                {f.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Main Split View: 65% Interactive ECharts Canvas + 35% Dish Drawer */}
      {overviewError ? (
        <div className="paper-card flex min-h-80 flex-col items-center justify-center p-8 text-center">
          <p className="font-serif text-xl font-bold text-ink">风味地图数据暂时不可用</p>
          <p className="mt-2 text-sm text-ink-muted">请刷新页面重试，或稍后再来探索。</p>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Left: Immersive ECharts Map Canvas */}
          <div className="lg:col-span-8">
            <FlavorAtlasChart
              scope={scope}
              regions={overview?.regions || []}
              cities={overview?.cities || []}
              selectedRegion={selectedRegion}
              selectedCity={selectedCity}
              onSelectRegion={handleSelectRegion}
              onSelectCity={handleSelectCity}
              onResetSelection={handleResetSelection}
            />

            {/* Compact Top Regions Strip (replaces the old 169-button wall!) */}
            {overview && overview.regions.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
                <span className="mr-1 font-medium text-ink-muted">热门风味地：</span>
                {overview.regions.slice(0, 8).map((r) => {
                  const active = selectedRegion === r.name;
                  return (
                    <button
                      key={r.name}
                      type="button"
                      onClick={() => handleSelectRegion(r.name)}
                      className={`rounded-full px-2.5 py-1 transition ${
                        active
                          ? "bg-terracotta text-paper shadow-soft"
                          : "border border-[#e3e6e0] bg-paper-card text-ink-muted hover:border-forest hover:text-forest"
                      }`}
                    >
                      {r.name.replace(/(壮族自治区|回族自治区|维吾尔自治区|特别行政区|自治区|省|市)$/, "")}
                      <span className="ml-1 opacity-75">{r.dish_count}</span>
                    </button>
                  );
                })}
                {selectedRegion && (
                  <button
                    type="button"
                    onClick={handleResetSelection}
                    className="ml-auto rounded-full border border-terracotta/30 bg-terracotta/10 px-2.5 py-1 text-[11px] font-medium text-terracotta transition hover:bg-terracotta hover:text-paper"
                  >
                    返回全图
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Right: Sticky Dish Explorer Drawer */}
          <aside
            ref={dishPanelRef}
            className="paper-card flex flex-col overflow-hidden lg:col-span-4 lg:h-[calc(100vh-225px)] lg:min-h-[560px]"
          >
            {/* Panel Header */}
            <div className="border-b border-[#e8e3d6] bg-[#faf7f0] p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-[11px] font-medium text-forest">
                    <MapPin className="h-3.5 w-3.5 text-terracotta" />
                    <span>
                      {selectedCity
                        ? "城市风味切片"
                        : selectedRegion
                          ? scope === "china"
                            ? "省域风味档案"
                            : "国家风味档案"
                          : scope === "china"
                            ? "全国风味精选"
                            : "全球风味精选"}
                    </span>
                  </div>
                  <h2 className="mt-1 truncate font-serif text-xl font-bold text-ink">
                    {dishesData?.region_title ||
                      (selectedRegion || (scope === "china" ? "中国风味全览" : "世界风味全览"))}
                  </h2>
                  <p className="mt-0.5 text-xs text-ink-muted">
                    {dishesData?.region_subtitle ||
                      (overviewLoading ? "正在统计地域风味…" : "点击地图探索各地菜谱")}
                  </p>
                </div>

                {(selectedRegion || selectedCity) && (
                  <button
                    type="button"
                    onClick={handleResetSelection}
                    className="shrink-0 rounded-lg border border-[#d6ded8] bg-paper px-2.5 py-1 text-[11px] font-medium text-ink-muted transition hover:border-forest hover:text-forest"
                  >
                    全图
                  </button>
                )}
              </div>

              {/* City sub-tabs inside the selected province/country */}
              {regionCities.length > 1 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedCity("");
                      setPage(1);
                    }}
                    className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                      !selectedCity
                        ? "bg-forest text-paper"
                        : "bg-paper text-ink-muted hover:text-ink"
                    }`}
                  >
                    全部城市
                  </button>
                  {regionCities.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => {
                        setSelectedCity(c.city);
                        setPage(1);
                      }}
                      className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                        selectedCity === c.city
                          ? "bg-terracotta text-paper"
                          : "bg-paper text-ink-muted hover:text-ink"
                      }`}
                    >
                      {c.city} ({c.dish_count})
                    </button>
                  ))}
                </div>
              )}

              {/* Sort Bar */}
              <div className="mt-3 flex items-center justify-between gap-2 text-xs">
                <span className="text-[11px] text-ink-muted">
                  共 <strong className="text-ink">{dishesData?.total ?? 0}</strong> 道匹配菜品
                </span>
                <div className="inline-flex rounded-lg border border-[#dce4dd] bg-paper p-0.5 text-[11px]">
                  {(
                    [
                      ["score", "高分优先"],
                      ["time", "最快上手"],
                      ["variants", "做法最多"],
                    ] as const
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => {
                        setSort(val);
                        setPage(1);
                      }}
                      className={`rounded-md px-2 py-1 transition ${
                        sort === val
                          ? "bg-forest font-medium text-paper"
                          : "text-ink-muted hover:text-ink"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Scrollable Dish Cards List */}
            <div className="flex-1 space-y-2.5 overflow-y-auto p-3.5">
              {dishesLoading ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="flex animate-pulse gap-3 rounded-xl border border-[#ebe4d5] bg-paper p-2.5"
                  >
                    <div className="h-20 w-20 shrink-0 rounded-lg bg-[#e6dfd1]" />
                    <div className="flex-1 space-y-2 py-1">
                      <div className="h-4 w-2/3 rounded bg-[#e6dfd1]" />
                      <div className="h-3 w-full rounded bg-[#ede7da]" />
                      <div className="h-3 w-1/2 rounded bg-[#ede7da]" />
                    </div>
                  </div>
                ))
              ) : !dishesData || dishesData.items.length === 0 ? (
                <div className="flex h-48 flex-col items-center justify-center text-center">
                  <Utensils className="h-7 w-7 text-ink-muted/50" />
                  <p className="mt-2 text-sm font-medium text-ink">暂无匹配的地域菜品</p>
                  <p className="mt-1 text-xs text-ink-muted">
                    试试切换筛选条件或点击其他省份探索
                  </p>
                </div>
              ) : (
                dishesData.items.map((dish) => (
                  <Link
                    key={dish.dish_id}
                    href={`/recipes/${dish.primary_recipe_slug}`}
                    className="group flex gap-3 rounded-xl border border-[#e6decb] bg-paper p-2.5 transition hover:border-forest hover:shadow-soft"
                  >
                    {/* Real Dish Cover Photo */}
                    <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-lg bg-[#efe9dc]">
                      {dish.cover_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={dish.cover_url}
                          alt={dish.name}
                          loading="lazy"
                          className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                        />
                      ) : (
                        <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-br from-[#eef3ed] to-[#efe7d8] text-ink-muted/70">
                          <Utensils className="h-5 w-5" />
                          <span className="mt-1 text-[10px]">实拍待补</span>
                        </div>
                      )}
                      {dish.review_score > 0 && (
                        <span className="absolute bottom-1 left-1 rounded-md bg-[#183f32]/85 px-1.5 py-0.5 text-[10px] font-semibold text-[#fcfaf5]">
                          {dish.review_score.toFixed(1)}
                        </span>
                      )}
                    </div>

                    {/* Dish Metadata */}
                    <div className="flex min-w-0 flex-1 flex-col justify-between">
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="truncate font-serif text-[15px] font-bold text-ink group-hover:text-forest">
                            {dish.name}
                          </h3>
                          <span className="shrink-0 rounded-full bg-forest-mist px-2 py-0.5 text-[10px] font-medium text-forest">
                            {dish.cuisine}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-ink-muted">
                          {dish.summary || dish.geo_note || "地道地域风味菜谱"}
                        </p>
                      </div>

                      <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] text-ink-muted">
                        <span className="inline-flex items-center gap-0.5">
                          <Clock className="h-3 w-3 text-forest" />
                          {dish.time_minutes} 分钟
                        </span>
                        <span className="inline-flex items-center gap-0.5">
                          <Flame className="h-3 w-3 text-terracotta" />
                          {dish.variant_count} 种做法
                        </span>
                        <span className="truncate text-[10px] text-ink-muted/80">
                          {dish.cultural_region
                            ? `${dish.cultural_region} · ${dish.city}`
                            : dish.city}
                        </span>
                      </div>
                    </div>
                  </Link>
                ))
              )}
            </div>

            {/* Pagination Footer */}
            {dishesData && dishesData.total > dishesData.page_size && (
              <div className="flex items-center justify-between border-t border-[#e8e3d6] bg-[#faf7f0] px-4 py-2.5 text-xs">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#d6ded8] bg-paper px-2.5 py-1 font-medium text-ink transition hover:border-forest disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  上一页
                </button>
                <span className="text-ink-muted">
                  第 <strong className="text-ink">{page}</strong> / {totalPages} 页
                </span>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#d6ded8] bg-paper px-2.5 py-1 font-medium text-ink transition hover:border-forest disabled:cursor-not-allowed disabled:opacity-40"
                >
                  下一页
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
