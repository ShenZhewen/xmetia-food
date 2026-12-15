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
      <div className="flex h-[56vh] min-h-[440px] w-full items-center justify-center rounded-2xl border border-[#e3ddd0] bg-[#f6f5f0] lg:h-[calc(100vh-205px)] lg:min-h-[580px]">
        <span className="text-xs text-ink-muted">正在加载风味地图…</span>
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
  { key: "all", label: "全部" },
  { key: "家常菜", label: "家常菜", cuisine: "家常菜" },
  { key: "川菜", label: "川菜", cuisine: "川菜" },
  { key: "粤菜", label: "粤菜", cuisine: "粤菜" },
  { key: "甜品烘焙", label: "甜品烘焙", cuisine: "甜品烘焙" },
  { key: "汤羹粥品", label: "汤羹粥品", cuisine: "汤羹粥品" },
  { key: "面点小吃", label: "面点小吃", cuisine: "面点小吃" },
  { key: "fast30", label: "30分钟快手", maxMinutes: 30 },
  { key: "top85", label: "高分精选", minScore: 85 },
];

export default function FlavorMapPage() {
  const [quickFilter, setQuickFilter] = useState<QuickFilterKey>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [searchFocused, setSearchFocused] = useState(false);

  const [selectedRegion, setSelectedRegion] = useState<string>("");
  const [selectedCity, setSelectedCity] = useState<string>("");
  const [sort, setSort] = useState<"score" | "time" | "variants">("score");
  const [page, setPage] = useState(1);

  const [overview, setOverview] = useState<MapOverviewResponse | null>(null);
  const [overviewError, setOverviewError] = useState(false);

  const [dishesData, setDishesData] = useState<MapDishesResponse | null>(null);
  const [dishesLoading, setDishesLoading] = useState(true);

  const dishPanelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 240);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const activeFilterConfig = useMemo(
    () => QUICK_FILTERS.find((f) => f.key === quickFilter) || QUICK_FILTERS[0],
    [quickFilter],
  );

  // Unified global overview (China 34 provinces + all world countries)
  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams({ scope: "all" });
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
      });

    return () => {
      cancelled = true;
    };
  }, [activeFilterConfig, debouncedQuery]);

  // Paginated dishes for selected province / country / city
  useEffect(() => {
    let cancelled = false;
    setDishesLoading(true);
    const params = new URLSearchParams({
      scope: "all",
      sort,
      page: String(page),
      page_size: "12",
    });
    if (selectedRegion) params.set("region", selectedRegion);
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
  }, [activeFilterConfig, debouncedQuery, page, selectedCity, selectedRegion, sort]);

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

  const handleSelectCity = useCallback((city: MapCityBubble) => {
    setSelectedRegion(city.country === "中国" ? city.province : city.country);
    setSelectedCity(city.city);
    setPage(1);
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      setTimeout(() => {
        dishPanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 150);
    }
  }, []);

  const handleResetSelection = useCallback(() => {
    setSelectedRegion("");
    setSelectedCity("");
    setPage(1);
  }, []);

  const regionCities = useMemo(() => {
    if (!overview || !selectedRegion) return [];
    return overview.cities
      .filter((c) => c.province === selectedRegion || c.country === selectedRegion)
      .slice(0, 12);
  }, [overview, selectedRegion]);

  const searchSuggestions = useMemo(() => {
    if (!overview || !searchInput.trim()) return [];
    const kw = searchInput.trim().toLowerCase();
    const matchedRegions = overview.regions
      .filter((r) => r.name.toLowerCase().includes(kw))
      .slice(0, 4)
      .map((r) => ({
        kind: "region" as const,
        label: r.name,
        sub: `${r.dish_count} 道`,
        region: r.name,
        cityObj: null as MapCityBubble | null,
      }));
    const matchedCities = overview.cities
      .filter(
        (c) =>
          c.city.toLowerCase().includes(kw) ||
          c.province.toLowerCase().includes(kw) ||
          c.country.toLowerCase().includes(kw),
      )
      .slice(0, 5)
      .map((c) => ({
        kind: "city" as const,
        label:
          c.province && c.province !== c.city
            ? `${c.province} · ${c.city}`
            : c.city,
        sub: `${c.dish_count} 道`,
        region: c.country === "中国" ? c.province : c.country,
        cityObj: c,
      }));
    return [...matchedRegions, ...matchedCities].slice(0, 6);
  }, [overview, searchInput]);

  const totalPages = dishesData
    ? Math.max(1, Math.ceil(dishesData.total / dishesData.page_size))
    : 1;

  return (
    <div className="space-y-4">
      {/* Minimalist Search & Filter Bar */}
      <div className="paper-card flex flex-col gap-3 p-3.5 lg:flex-row lg:items-center lg:justify-between">
        <div className="relative w-full lg:w-72 lg:shrink-0">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
          <input
            type="text"
            value={searchInput}
            onFocus={() => setSearchFocused(true)}
            onBlur={() => setTimeout(() => setSearchFocused(false), 180)}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="搜省份、国家、城市或菜名…"
            className="w-full rounded-xl border border-[#e2dcd0] bg-paper py-2 pl-9 pr-8 text-xs text-ink outline-none transition placeholder:text-ink-muted/70 focus:border-forest"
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
            <div className="absolute left-0 right-0 top-full z-30 mt-1.5 overflow-hidden rounded-xl border border-[#e2dcd0] bg-[#fffdf9] py-1 shadow-lg">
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
                  className="flex w-full items-center justify-between px-3 py-2 text-left text-xs transition hover:bg-paper-warm"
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
                    ? "bg-forest text-paper"
                    : "border border-[#e6e1d6] bg-paper text-ink-muted hover:border-forest/40 hover:text-ink"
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

      {/* Main Split View: Unified World+China Map + Clean Dish Panel */}
      {overviewError ? (
        <div className="paper-card flex min-h-80 flex-col items-center justify-center p-8 text-center">
          <p className="font-serif text-lg font-bold text-ink">风味地图暂时不可用</p>
          <p className="mt-1 text-xs text-ink-muted">请刷新页面重试。</p>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <FlavorAtlasChart
              regions={overview?.regions || []}
              cities={overview?.cities || []}
              selectedRegion={selectedRegion}
              selectedCity={selectedCity}
              onSelectRegion={handleSelectRegion}
              onSelectCity={handleSelectCity}
              onResetSelection={handleResetSelection}
            />
          </div>

          <aside
            ref={dishPanelRef}
            className="paper-card flex flex-col overflow-hidden lg:col-span-4 lg:h-[calc(100vh-205px)] lg:min-h-[580px]"
          >
            <div className="border-b border-[#ebe5d8] bg-[#fbf9f3] p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="truncate font-serif text-xl font-bold text-ink">
                    {dishesData?.region_title || selectedRegion || "风味精选"}
                  </h2>
                  <p className="mt-0.5 text-xs text-ink-muted">
                    {dishesData ? `共 ${dishesData.total} 道菜谱` : "加载中…"}
                  </p>
                </div>

                {(selectedRegion || selectedCity) && (
                  <button
                    type="button"
                    onClick={handleResetSelection}
                    className="shrink-0 rounded-lg border border-[#e2dcd0] bg-paper px-2.5 py-1 text-[11px] text-ink-muted transition hover:border-forest hover:text-forest"
                  >
                    全图
                  </button>
                )}
              </div>

              {regionCities.length > 1 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedCity("");
                      setPage(1);
                    }}
                    className={`rounded-full px-2.5 py-1 text-[11px] transition ${
                      !selectedCity
                        ? "bg-forest text-paper"
                        : "bg-paper text-ink-muted hover:text-ink"
                    }`}
                  >
                    全部
                  </button>
                  {regionCities.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => {
                        setSelectedCity(c.city);
                        setPage(1);
                      }}
                      className={`rounded-full px-2.5 py-1 text-[11px] transition ${
                        selectedCity === c.city
                          ? "bg-terracotta text-paper"
                          : "bg-paper text-ink-muted hover:text-ink"
                      }`}
                    >
                      {c.city}
                    </button>
                  ))}
                </div>
              )}

              <div className="mt-3 flex items-center justify-end">
                <div className="inline-flex rounded-lg border border-[#e3ddd0] bg-paper p-0.5 text-[11px]">
                  {(
                    [
                      ["score", "高分"],
                      ["time", "快手"],
                      ["variants", "热门"],
                    ] as const
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => {
                        setSort(val);
                        setPage(1);
                      }}
                      className={`rounded-md px-2.5 py-1 transition ${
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

            <div className="flex-1 space-y-2.5 overflow-y-auto p-3.5">
              {dishesLoading ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="flex animate-pulse gap-3 rounded-xl border border-[#eee8dc] bg-paper p-2.5"
                  >
                    <div className="h-20 w-20 shrink-0 rounded-lg bg-[#eae4d8]" />
                    <div className="flex-1 space-y-2 py-1">
                      <div className="h-4 w-2/3 rounded bg-[#eae4d8]" />
                      <div className="h-3 w-full rounded bg-[#f1ece2]" />
                      <div className="h-3 w-1/2 rounded bg-[#f1ece2]" />
                    </div>
                  </div>
                ))
              ) : !dishesData || dishesData.items.length === 0 ? (
                <div className="flex h-48 flex-col items-center justify-center text-center">
                  <Utensils className="h-6 w-6 text-ink-muted/40" />
                  <p className="mt-2 text-xs text-ink-muted">该区域暂无匹配菜谱</p>
                </div>
              ) : (
                dishesData.items.map((dish) => (
                  <Link
                    key={dish.dish_id}
                    href={`/recipes/${dish.primary_recipe_slug}`}
                    className="group flex gap-3 rounded-xl border border-[#ebe4d7] bg-paper p-2.5 transition hover:border-forest/50 hover:shadow-sm"
                  >
                    <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-lg bg-[#f1ece2]">
                      {dish.cover_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={dish.cover_url}
                          alt={dish.name}
                          loading="lazy"
                          className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                        />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-ink-muted/40">
                          <Utensils className="h-5 w-5" />
                        </div>
                      )}
                    </div>

                    <div className="flex min-w-0 flex-1 flex-col justify-between">
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="truncate font-serif text-[15px] font-bold text-ink group-hover:text-forest">
                            {dish.name}
                          </h3>
                          <span className="shrink-0 rounded-full bg-forest-mist/70 px-2 py-0.5 text-[10px] font-medium text-forest">
                            {dish.cuisine}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-ink-muted">
                          {dish.summary || dish.geo_note || ""}
                        </p>
                      </div>

                      <div className="mt-1.5 flex items-center gap-2.5 text-[11px] text-ink-muted">
                        <span className="inline-flex items-center gap-0.5">
                          <Clock className="h-3 w-3 text-forest/75" />
                          {dish.time_minutes} 分钟
                        </span>
                        <span className="inline-flex items-center gap-0.5">
                          <Flame className="h-3 w-3 text-terracotta/80" />
                          {dish.variant_count} 做法
                        </span>
                        <span className="ml-auto truncate text-[10px] text-ink-muted/75">
                          {dish.city}
                        </span>
                      </div>
                    </div>
                  </Link>
                ))
              )}
            </div>

            {dishesData && dishesData.total > dishesData.page_size && (
              <div className="flex items-center justify-between border-t border-[#ebe5d8] bg-[#fbf9f3] px-4 py-2.5 text-xs">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#e2dcd0] bg-paper px-2.5 py-1 text-ink transition hover:border-forest disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  上一页
                </button>
                <span className="text-ink-muted">
                  {page} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#e2dcd0] bg-paper px-2.5 py-1 text-ink transition hover:border-forest disabled:opacity-40"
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
