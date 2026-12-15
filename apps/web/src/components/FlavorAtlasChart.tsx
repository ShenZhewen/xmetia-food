"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { Compass, Layers, Minus, Plus, RotateCcw } from "lucide-react";
import type { MapCityBubble, MapRegionAggregate } from "@/lib/types";

interface FlavorAtlasChartProps {
  scope: "china" | "world";
  regions: MapRegionAggregate[];
  cities: MapCityBubble[];
  selectedRegion: string;
  selectedCity: string;
  onSelectRegion: (regionName: string) => void;
  onSelectCity: (city: MapCityBubble) => void;
  onResetSelection: () => void;
}

interface GeoFeature {
  type: string;
  properties?: Record<string, unknown>;
  geometry?: unknown;
}

interface GeoCollection {
  type: "FeatureCollection";
  features: GeoFeature[];
}

const COMPACT_PROVINCES = new Set([
  "北京市",
  "天津市",
  "上海市",
  "香港特别行政区",
  "澳门特别行政区",
  "台湾省",
  "海南省",
  "宁夏回族自治区",
]);

const SHORT_PROVINCE_NAME: Record<string, string> = {
  北京市: "北京",
  天津市: "天津",
  河北省: "河北",
  山西省: "山西",
  内蒙古自治区: "内蒙古",
  辽宁省: "辽宁",
  吉林省: "吉林",
  黑龙江省: "黑龙江",
  上海市: "上海",
  江苏省: "江苏",
  浙江省: "浙江",
  安徽省: "安徽",
  福建省: "福建",
  江西省: "江西",
  山东省: "山东",
  河南省: "河南",
  湖北省: "湖北",
  湖南省: "湖南",
  广东省: "广东",
  广西壮族自治区: "广西",
  海南省: "海南",
  重庆市: "重庆",
  四川省: "四川",
  贵州省: "贵州",
  云南省: "云南",
  西藏自治区: "西藏",
  陕西省: "陕西",
  甘肃省: "甘肃",
  青海省: "青海",
  宁夏回族自治区: "宁夏",
  新疆维吾尔自治区: "新疆",
  台湾省: "台湾",
  香港特别行政区: "香港",
  澳门特别行政区: "澳门",
};

const registeredMaps = new Set<string>();
const geoCenterCache = new Map<string, [number, number]>();

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function bubbleSize(count: number, focused: boolean): number {
  const base = 9 + Math.log2(Math.max(1, count) + 1) * 3.6;
  return Math.round(Math.max(10, Math.min(34, focused ? base + 3 : base)));
}

export function FlavorAtlasChart({
  scope,
  regions,
  cities,
  selectedRegion,
  selectedCity,
  onSelectRegion,
  onSelectCity,
  onResetSelection,
}: FlavorAtlasChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [mapError, setMapError] = useState(false);
  const [zoomLevel, setZoomLevel] = useState<number>(1.2);
  const [isTouchViewport, setIsTouchViewport] = useState(false);

  const mapName = scope === "china" ? "china_provinces" : "world_zh";

  useEffect(() => {
    const check = () => setIsTouchViewport(window.innerWidth < 1024);
    check();
    window.addEventListener("resize", check);
    return () => window.removeEventListener("resize", check);
  }, []);

  // Load and register GeoJSON once per scope
  useEffect(() => {
    let cancelled = false;
    setMapError(false);

    if (registeredMaps.has(mapName)) {
      setMapReady(true);
      return;
    }

    setMapReady(false);
    const url =
      scope === "china"
        ? "/data/china-provinces.geo.json"
        : "/data/countries.geo.json";

    fetch(url, { cache: "force-cache" })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<GeoCollection>;
      })
      .then((raw) => {
        if (cancelled) return;
        let normalized: GeoCollection = raw;

        if (scope === "china") {
          normalized = {
            type: "FeatureCollection",
            features: raw.features.map((f) => {
              const props = { ...(f.properties || {}) };
              const name = String(props.name || "").trim();
              if (!name) {
                props.name = "南海诸岛线";
              } else {
                const center = props.centroid || props.center;
                if (Array.isArray(center) && center.length === 2) {
                  geoCenterCache.set(`china:${name}`, [
                    Number(center[0]),
                    Number(center[1]),
                  ]);
                }
              }
              return { ...f, properties: props };
            }),
          };
        } else {
          normalized = {
            type: "FeatureCollection",
            features: raw.features
              .filter((f) => {
                const p = f.properties || {};
                return p.ADMIN !== "Antarctica" && p.NAME_ZH !== "南极洲";
              })
              .map((f) => {
                const props = { ...(f.properties || {}) };
                const zhName = String(
                  props.NAME_ZH || props.NAME || props.ADMIN || "",
                ).trim();
                props.name = zhName;
                if (
                  typeof props.LABEL_X === "number" &&
                  typeof props.LABEL_Y === "number"
                ) {
                  geoCenterCache.set(`world:${zhName}`, [
                    props.LABEL_X,
                    props.LABEL_Y,
                  ]);
                }
                return { ...f, properties: props };
              }),
          };
        }

        echarts.registerMap(mapName, normalized as never);
        registeredMaps.add(mapName);
        setMapReady(true);
      })
      .catch(() => {
        if (!cancelled) setMapError(true);
      });

    return () => {
      cancelled = true;
    };
  }, [mapName, scope]);

  // Initialize ECharts instance
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const instance = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = instance;

    const resizeObserver = new ResizeObserver(() => {
      instance.resize();
    });
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      instance.dispose();
      chartRef.current = null;
    };
  }, []);

  const regionLookup = useMemo(() => {
    const map = new Map<string, MapRegionAggregate>();
    for (const r of regions) {
      map.set(r.name, r);
    }
    return map;
  }, [regions]);

  // Determine which city bubbles to render:
  // - If a province/country is selected -> show ALL cities in that province/country (spotlight drill-down)
  // - Otherwise -> show only top 12 hotspots so overview stays crisp and never crowded
  const displayedCities = useMemo(() => {
    if (selectedRegion) {
      return cities.filter((c) =>
        scope === "china"
          ? c.province === selectedRegion
          : c.country === selectedRegion,
      );
    }
    return cities.slice(0, 12);
  }, [cities, scope, selectedRegion]);

  // Compute target center & zoom for smooth spotlight drill-down
  const cameraTarget = useMemo(() => {
    if (selectedRegion) {
      const geoCenter = geoCenterCache.get(`${scope}:${selectedRegion}`);
      const reg = regionLookup.get(selectedRegion);
      const center: [number, number] = geoCenter
        ? geoCenter
        : reg?.longitude != null && reg?.latitude != null
          ? [reg.longitude, reg.latitude]
          : scope === "china"
            ? [104.5, 35.8]
            : [15, 22];
      const zoom =
        scope === "china"
          ? COMPACT_PROVINCES.has(selectedRegion)
            ? 4.6
            : 2.8
          : selectedRegion === "中国" || selectedRegion === "美国" || selectedRegion === "俄罗斯"
            ? 2.2
            : 3.6;
      return { center, zoom };
    }
    return scope === "china"
      ? { center: [104.5, 35.8] as [number, number], zoom: 1.22 }
      : { center: [18, 22] as [number, number], zoom: 1.15 };
  }, [regionLookup, scope, selectedRegion]);

  // Apply ECharts option
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !mapReady) return;

    const mapSeriesData = regions.map((r) => ({
      name: r.name,
      value: r.dish_count,
      city_count: r.city_count,
      top_cuisines: r.top_cuisines,
      sample_dishes: r.sample_dishes,
      selected: r.name === selectedRegion,
    }));

    // Dim non-selected regions when spotlighting a province/country
    const geoRegionsConfig: Array<Record<string, unknown>> = [
      {
        name: "南海诸岛线",
        silent: true,
        itemStyle: {
          areaColor: "transparent",
          borderColor: "#8ca095",
          borderWidth: 1.1,
          borderType: "dashed",
        },
      },
    ];

    if (selectedRegion) {
      geoRegionsConfig.push({
        name: selectedRegion,
        itemStyle: {
          areaColor: "#255744",
          borderColor: "#c2593f",
          borderWidth: 2,
          shadowColor: "rgba(24, 63, 50, 0.25)",
          shadowBlur: 12,
        },
        label: {
          show: true,
          color: "#fcfaf5",
          fontWeight: 600,
        },
      });
    }

    const scatterData = displayedCities.map((city) => {
      const isSelected = selectedCity === city.city && (!selectedRegion || city.province === selectedRegion || city.country === selectedRegion);
      return {
        name: city.city,
        value: [city.longitude, city.latitude, city.dish_count],
        cityObj: city,
        symbolSize: bubbleSize(city.dish_count, Boolean(selectedRegion)),
        itemStyle: {
          color: isSelected ? "#a73d24" : "#c2593f",
          borderColor: "#fcfaf5",
          borderWidth: isSelected ? 2.6 : 1.8,
          shadowBlur: isSelected ? 14 : 8,
          shadowColor: "rgba(194, 89, 63, 0.45)",
        },
        label: {
          show: Boolean(selectedRegion) || city.dish_count >= 120,
          formatter: `${city.city} ${city.dish_count}`,
          position: "top" as const,
          distance: 5,
          color: "#1b2822",
          fontSize: selectedRegion ? 12 : 11,
          fontWeight: 600,
          backgroundColor: "rgba(252, 250, 245, 0.86)",
          borderColor: "rgba(194, 89, 63, 0.28)",
          borderWidth: 1,
          borderRadius: 999,
          padding: [2, 6],
        },
      };
    });

    const option: echarts.EChartsOption = {
      animationDurationUpdate: 450,
      animationEasingUpdate: "cubicOut",
      tooltip: {
        trigger: "item",
        confine: true,
        backgroundColor: "rgba(252, 250, 245, 0.96)",
        borderColor: "#d5ddd7",
        borderWidth: 1,
        padding: [10, 14],
        textStyle: {
          color: "#1c2621",
          fontSize: 12,
        },
        extraCssText:
          "border-radius: 12px; box-shadow: 0 10px 28px rgba(24, 63, 50, 0.14); max-width: 260px;",
        formatter: (params: unknown) => {
          const p = params as {
            seriesType?: string;
            name?: string;
            value?: number | [number, number, number];
            data?: {
              cityObj?: MapCityBubble;
              city_count?: number;
              top_cuisines?: string[];
              sample_dishes?: string[];
            };
          };
          if (p.seriesType === "effectScatter" || p.seriesType === "scatter") {
            const c = p.data?.cityObj;
            if (!c) return "";
            const cuisines = c.top_cuisines.length
              ? `<div style="margin-top:4px;color:#4f6158;font-size:11px;">代表菜系：${escapeHtml(c.top_cuisines.join(" · "))}</div>`
              : "";
            const samples = c.sample_dishes.length
              ? `<div style="margin-top:4px;color:#6b746f;font-size:11px;">热门：${escapeHtml(c.sample_dishes.join("、"))}</div>`
              : "";
            const regionLine =
              c.province && c.province !== c.city
                ? `${escapeHtml(c.province)} · `
                : "";
            return `
              <div style="font-weight:700;font-size:13px;color:#183f32;">${regionLine}${escapeHtml(c.city)}</div>
              <div style="margin-top:3px;">收录 <strong style="color:#c2593f;">${c.dish_count}</strong> 道菜品</div>
              ${cuisines}${samples}
              <div style="margin-top:6px;color:#183f32;font-size:11px;">点击查看该城菜谱 →</div>
            `;
          }

          const regionName = String(p.name || "");
          if (!regionName || regionName === "南海诸岛线") return "";
          const count = typeof p.value === "number" && !Number.isNaN(p.value) ? p.value : 0;
          if (count === 0) {
            return `<div style="font-weight:700;color:#183f32;">${escapeHtml(regionName)}</div><div style="margin-top:2px;color:#6b746f;">当前筛选条件下暂无收录菜品</div>`;
          }
          const cityCount = p.data?.city_count ?? 0;
          const cuisines = (p.data?.top_cuisines || []).slice(0, 3);
          const samples = (p.data?.sample_dishes || []).slice(0, 3);
          return `
            <div style="font-weight:700;font-size:13px;color:#183f32;">${escapeHtml(regionName)}</div>
            <div style="margin-top:3px;">收录 <strong style="color:#c2593f;">${count}</strong> 道菜 · ${cityCount} 个风味城市</div>
            ${cuisines.length ? `<div style="margin-top:4px;color:#4f6158;font-size:11px;">风味：${escapeHtml(cuisines.join(" · "))}</div>` : ""}
            ${samples.length ? `<div style="margin-top:4px;color:#6b746f;font-size:11px;">代表：${escapeHtml(samples.join("、"))}</div>` : ""}
            <div style="margin-top:6px;color:#183f32;font-size:11px;">点击下钻查看城市分布 →</div>
          `;
        },
      },
      visualMap: {
        type: "piecewise",
        left: 14,
        bottom: 14,
        itemWidth: 12,
        itemHeight: 10,
        itemGap: 6,
        textGap: 6,
        seriesIndex: 0,
        backgroundColor: "rgba(252, 250, 245, 0.88)",
        borderColor: "#dce4dd",
        borderWidth: 1,
        padding: [8, 10],
        textStyle: {
          color: "#43524a",
          fontSize: 11,
        },
        pieces: [
          { min: 350, label: "350+ 道", color: "#183f32" },
          { min: 120, max: 349, label: "120–349 道", color: "#356e57" },
          { min: 40, max: 119, label: "40–119 道", color: "#6fa188" },
          { min: 10, max: 39, label: "10–39 道", color: "#adcbb8" },
          { min: 1, max: 9, label: "1–9 道", color: "#d9e7de" },
          { max: 0, label: "暂未收录", color: "#ebe4d6" },
        ],
      },
      geo: {
        map: mapName,
        roam: isTouchViewport ? "move" : true,
        center: cameraTarget.center,
        zoom: cameraTarget.zoom,
        scaleLimit: { min: 1, max: 10 },
        itemStyle: {
          areaColor: selectedRegion ? "#efebe1" : "#ebe4d6",
          borderColor: selectedRegion ? "#d4ccb9" : "#b8ae99",
          borderWidth: 0.85,
        },
        emphasis: {
          itemStyle: {
            areaColor: "#c9dfcf",
            borderColor: "#183f32",
            borderWidth: 1.4,
          },
          label: {
            show: true,
            color: "#183f32",
            fontSize: 11,
            fontWeight: 600,
            formatter: (p: { name: string }) =>
              scope === "china"
                ? SHORT_PROVINCE_NAME[p.name] || p.name
                : p.name,
          },
        },
        label: {
          show: scope === "china" && !selectedRegion,
          color: "#3d4d45",
          fontSize: 10,
          formatter: (p: { name: string }) =>
            p.name === "南海诸岛线"
              ? ""
              : SHORT_PROVINCE_NAME[p.name] || "",
        },
        regions: geoRegionsConfig,
      },
      series: [
        {
          name: "地域风味热力",
          type: "map",
          geoIndex: 0,
          data: mapSeriesData,
        },
        {
          name: "城市风味热点",
          type: selectedRegion ? "effectScatter" : "scatter",
          coordinateSystem: "geo",
          rippleEffect: {
            brushType: "stroke",
            scale: 2.6,
            period: 4,
          },
          zlevel: 2,
          labelLayout: {
            hideOverlap: true,
          },
          emphasis: {
            scale: 1.18,
          },
          data: scatterData,
        },
      ],
    };

    chart.setOption(option, { notMerge: true });
    setZoomLevel(cameraTarget.zoom);

    const handleClick = (params: {
      seriesType?: string;
      name?: string;
      data?: { cityObj?: MapCityBubble };
    }) => {
      if (params.seriesType === "effectScatter" || params.seriesType === "scatter") {
        if (params.data?.cityObj) {
          onSelectCity(params.data.cityObj);
        }
        return;
      }
      const regionName = String(params.name || "").trim();
      if (!regionName || regionName === "南海诸岛线") return;
      onSelectRegion(regionName);
    };

    const handleRoam = () => {
      const opt = chart.getOption() as { geo?: Array<{ zoom?: number }> };
      const z = opt.geo?.[0]?.zoom;
      if (typeof z === "number") {
        setZoomLevel(Number(z.toFixed(2)));
      }
    };

    chart.off("click");
    chart.off("georoam");
    chart.on("click", handleClick as never);
    chart.on("georoam", handleRoam);
  }, [
    cameraTarget,
    displayedCities,
    isTouchViewport,
    mapName,
    mapReady,
    onSelectCity,
    onSelectRegion,
    regions,
    scope,
    selectedCity,
    selectedRegion,
  ]);

  const adjustZoom = useCallback((factor: number) => {
    const chart = chartRef.current;
    if (!chart) return;
    const opt = chart.getOption() as {
      geo?: Array<{ zoom?: number; center?: [number, number] }>;
    };
    const currentZoom = opt.geo?.[0]?.zoom ?? 1.2;
    const nextZoom = Math.max(1, Math.min(10, Number((currentZoom * factor).toFixed(2))));
    chart.setOption({ geo: [{ zoom: nextZoom }] });
    setZoomLevel(nextZoom);
  }, []);

  const resetCamera = useCallback(() => {
    onResetSelection();
    const chart = chartRef.current;
    if (!chart) return;
    const defaultCam =
      scope === "china"
        ? { center: [104.5, 35.8], zoom: 1.22 }
        : { center: [18, 22], zoom: 1.15 };
    chart.setOption({ geo: [defaultCam] });
    setZoomLevel(defaultCam.zoom);
  }, [onResetSelection, scope]);

  return (
    <div className="relative h-[55vh] min-h-[420px] w-full overflow-hidden rounded-2xl border border-[#d6ded8] bg-gradient-to-br from-[#f6f2e8] via-[#f2f4ee] to-[#eae5d8] lg:h-[calc(100vh-225px)] lg:min-h-[560px]">
      <div ref={containerRef} className="h-full w-full" />

      {/* Top-left Breadcrumb & Drill-down Hint */}
      <div className="pointer-events-none absolute left-3.5 top-3.5 flex flex-wrap items-center gap-2">
        <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-[#d5ddd7] bg-[#fcfaf5]/95 px-3 py-1.5 text-xs font-medium text-ink shadow-soft backdrop-blur">
          <Compass className="h-3.5 w-3.5 text-forest" />
          <button
            type="button"
            onClick={resetCamera}
            className={`transition hover:text-forest ${!selectedRegion ? "font-bold text-forest" : "text-ink-muted"}`}
          >
            {scope === "china" ? "中国全图" : "世界全图"}
          </button>
          {selectedRegion && (
            <>
              <span className="text-ink-muted/60">/</span>
              <button
                type="button"
                onClick={() => onSelectRegion(selectedRegion)}
                className={`transition hover:text-forest ${!selectedCity ? "font-bold text-terracotta" : "text-ink-muted"}`}
              >
                {selectedRegion}
              </button>
            </>
          )}
          {selectedCity && (
            <>
              <span className="text-ink-muted/60">/</span>
              <span className="font-bold text-terracotta">{selectedCity}</span>
            </>
          )}
        </div>

        <span className="hidden items-center gap-1 rounded-full bg-[#183f32]/85 px-2.5 py-1 text-[11px] text-[#fcfaf5] shadow-soft sm:inline-flex">
          <Layers className="h-3 w-3" />
          {selectedRegion
            ? `已聚焦 ${selectedRegion} · 显示 ${displayedCities.length} 个城市节点`
            : scope === "china"
              ? "点击任意省份下钻查看城市分布"
              : "点击任意国家下钻查看城市分布"}
        </span>
      </div>

      {/* Bottom-right Zoom & Reset Controls */}
      <div className="absolute bottom-3.5 right-3.5 flex flex-col gap-1.5">
        <button
          type="button"
          onClick={() => adjustZoom(1.4)}
          title="放大地图"
          aria-label="放大地图"
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#d5ddd7] bg-[#fcfaf5]/95 text-ink shadow-soft transition hover:border-forest hover:text-forest"
        >
          <Plus className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={() => adjustZoom(0.72)}
          title="缩小地图"
          aria-label="缩小地图"
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#d5ddd7] bg-[#fcfaf5]/95 text-ink shadow-soft transition hover:border-forest hover:text-forest"
        >
          <Minus className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={resetCamera}
          title="复位全图"
          aria-label="复位全图"
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#d5ddd7] bg-[#fcfaf5]/95 text-ink shadow-soft transition hover:border-terracotta hover:text-terracotta"
        >
          <RotateCcw className="h-4 w-4" />
        </button>
        <div className="rounded-lg bg-[#fcfaf5]/90 px-1.5 py-0.5 text-center text-[10px] font-medium text-ink-muted">
          {Math.round(zoomLevel * 100)}%
        </div>
      </div>

      {/* Loading / Error Overlay */}
      {(!mapReady || mapError) && (
        <div className="absolute inset-0 flex items-center justify-center bg-[#f6f2e8]/80 backdrop-blur-sm">
          <div className="rounded-2xl border border-[#d6ded8] bg-paper-card px-5 py-3 text-sm text-ink-muted shadow-soft">
            {mapError ? "地图矢量边界加载失败，请刷新重试。" : "正在加载高清矢量省界底图…"}
          </div>
        </div>
      )}
    </div>
  );
}
