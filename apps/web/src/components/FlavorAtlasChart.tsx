"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { Globe2, Minus, Plus, RotateCcw } from "lucide-react";
import type { MapCityBubble, MapRegionAggregate } from "@/lib/types";

interface FlavorAtlasChartProps {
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

interface FeatureMeta {
  name: string;
  country: string;
  short: string;
  kind: string;
  center: [number, number] | null;
}

const CHINA_PROVINCE_SHORT: Record<string, string> = {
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

const COMPACT_REGIONS = new Set([
  "北京市",
  "天津市",
  "上海市",
  "香港特别行政区",
  "澳门特别行政区",
  "台湾省",
  "海南省",
  "宁夏回族自治区",
  "新加坡",
]);

const MAP_NAME = "world_china_admin1_atlas";
const DEFAULT_CHINA_CAMERA = {
  center: [104.5, 35.2] as [number, number],
  zoom: 4.1,
};
const WORLD_OVERVIEW_CAMERA = {
  center: [24, 24] as [number, number],
  zoom: 1.25,
};

let atlasRegistered = false;
const featureMetaCache = new Map<string, FeatureMeta>();
const countryFeaturesCache = new Map<string, FeatureMeta[]>();
const countryCenterCache = new Map<string, [number, number]>();
const chinaProvinceSet = new Set<string>(Object.keys(CHINA_PROVINCE_SHORT));

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function bubbleSize(count: number, focused: boolean): number {
  const base = 7.5 + Math.log2(Math.max(1, count) + 1) * 2.7;
  return Math.round(Math.max(8, Math.min(26, focused ? base + 3 : base)));
}

export function FlavorAtlasChart({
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
  const [mapReady, setMapReady] = useState(atlasRegistered);
  const [mapError, setMapError] = useState(false);
  const [isTouchViewport, setIsTouchViewport] = useState(false);

  useEffect(() => {
    const check = () => setIsTouchViewport(window.innerWidth < 1024);
    check();
    window.addEventListener("resize", check);
    return () => window.removeEventListener("resize", check);
  }, []);

  // Load unified Global Admin-1 + China 34 Provinces GeoJSON once
  useEffect(() => {
    if (atlasRegistered) {
      setMapReady(true);
      return;
    }
    let cancelled = false;
    fetch("/data/world-china-atlas.geo.json", { cache: "force-cache" })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<GeoCollection>;
      })
      .then((geo) => {
        if (cancelled) return;
        const countryCoords = new Map<string, { lon: number; lat: number; n: number }>();

        for (const f of geo.features) {
          const p = f.properties || {};
          const name = String(p.name || "").trim();
          const country = String(p.country || "").trim();
          const short = String(p.short || name).trim();
          const kind = String(p.kind || "");
          const rawCenter = p.center;
          const center: [number, number] | null =
            Array.isArray(rawCenter) && rawCenter.length === 2
              ? [Number(rawCenter[0]), Number(rawCenter[1])]
              : null;

          if (!name || kind === "border") continue;
          const meta: FeatureMeta = { name, country, short, kind, center };
          featureMetaCache.set(name, meta);

          if (country && kind !== "china_province") {
            const list = countryFeaturesCache.get(country) || [];
            list.push(meta);
            countryFeaturesCache.set(country, list);
            if (center) {
              const acc = countryCoords.get(country) || { lon: 0, lat: 0, n: 0 };
              acc.lon += center[0];
              acc.lat += center[1];
              acc.n += 1;
              countryCoords.set(country, acc);
            }
          }
        }

        for (const [country, acc] of countryCoords.entries()) {
          if (acc.n > 0) {
            countryCenterCache.set(country, [
              Number((acc.lon / acc.n).toFixed(2)),
              Number((acc.lat / acc.n).toFixed(2)),
            ]);
          }
        }

        echarts.registerMap(MAP_NAME, geo as never);
        atlasRegistered = true;
        setMapReady(true);
      })
      .catch(() => {
        if (!cancelled) setMapError(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Initialize ECharts canvas
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const instance = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = instance;

    const resizeObserver = new ResizeObserver(() => instance.resize());
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      instance.dispose();
      chartRef.current = null;
    };
  }, []);

  const regionLookup = useMemo(() => {
    const map = new Map<string, MapRegionAggregate>();
    for (const r of regions) map.set(r.name, r);
    return map;
  }, [regions]);

  // Map overseas cities to their nearest Admin-1 province/state feature inside the same country
  const admin1CityMap = useMemo(() => {
    const map = new Map<string, { count: number; cities: MapCityBubble[] }>();
    if (!mapReady) return map;

    for (const city of cities) {
      if (city.country === "中国") continue;
      const candidates = countryFeaturesCache.get(city.country);
      if (!candidates || candidates.length === 0) continue;

      let best: FeatureMeta | null = null;
      let bestDist = Number.POSITIVE_INFINITY;
      for (const feat of candidates) {
        if (!feat.center) continue;
        const dLon = feat.center[0] - city.longitude;
        const dLat = feat.center[1] - city.latitude;
        const d2 = dLon * dLon + dLat * dLat;
        if (d2 < bestDist) {
          bestDist = d2;
          best = feat;
        }
      }
      if (!best) best = candidates[0];
      const bucket = map.get(best.name) || { count: 0, cities: [] };
      bucket.count += city.dish_count;
      bucket.cities.push(city);
      map.set(best.name, bucket);
    }
    return map;
  }, [cities, mapReady]);

  // Show cities inside selected region, or top global hotspots in overview
  const displayedCities = useMemo(() => {
    if (selectedRegion) {
      return cities.filter(
        (c) => c.province === selectedRegion || c.country === selectedRegion,
      );
    }
    return cities.slice(0, 14);
  }, [cities, selectedRegion]);

  // Camera target: default centered softly on China (all world provinces draggable around it)
  const cameraTarget = useMemo(() => {
    if (selectedRegion) {
      const chinaMeta = featureMetaCache.get(selectedRegion);
      const foreignCenter = countryCenterCache.get(selectedRegion);
      const reg = regionLookup.get(selectedRegion);
      const center: [number, number] = chinaMeta?.center
        ? chinaMeta.center
        : reg?.longitude != null && reg?.latitude != null
          ? [reg.longitude, reg.latitude]
          : foreignCenter
            ? foreignCenter
            : DEFAULT_CHINA_CAMERA.center;

      const isChinaProv = chinaProvinceSet.has(selectedRegion);
      const zoom = COMPACT_REGIONS.has(selectedRegion)
        ? 10.5
        : isChinaProv
          ? 7.2
          : selectedRegion === "美国" ||
              selectedRegion === "俄罗斯" ||
              selectedRegion === "加拿大"
            ? 2.8
            : 5.4;
      return { center, zoom };
    }
    return DEFAULT_CHINA_CAMERA;
  }, [regionLookup, selectedRegion]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !mapReady) return;

    // Build choropleth values for China 34 provinces + foreign Admin-1 provinces
    const mapSeriesData: Array<{
      name: string;
      value: number;
      city_count?: number;
      top_cuisines?: string[];
      countryName?: string;
      countryTotal?: number;
    }> = [];

    // 1. China 34 provinces
    for (const r of regions) {
      if (chinaProvinceSet.has(r.name)) {
        mapSeriesData.push({
          name: r.name,
          value: r.dish_count,
          city_count: r.city_count,
          top_cuisines: r.top_cuisines,
          countryName: "中国",
          countryTotal: r.dish_count,
        });
      } else {
        // 2. Foreign country -> color its Admin-1 provinces!
        const countryFeats = countryFeaturesCache.get(r.name) || [];
        for (const feat of countryFeats) {
          const matched = admin1CityMap.get(feat.name);
          // Provinces with exact city dishes get their exact count; sibling provinces in the same country get a subtle base tint (1)
          mapSeriesData.push({
            name: feat.name,
            value: matched ? matched.count : 1,
            city_count: matched ? matched.cities.length : 0,
            top_cuisines: r.top_cuisines,
            countryName: r.name,
            countryTotal: r.dish_count,
          });
        }
      }
    }

    const geoRegionsConfig: Array<Record<string, unknown>> = [
      {
        name: "南海诸岛线",
        silent: true,
        itemStyle: {
          areaColor: "transparent",
          borderColor: "#b8c4bd",
          borderWidth: 1,
          borderType: "dashed",
        },
      },
    ];

    // China 34 provinces: crisp warm border so China is gently highlighted on the global province map
    for (const prov of chinaProvinceSet) {
      const hasData = (regionLookup.get(prov)?.dish_count || 0) > 0;
      if (prov === selectedRegion) {
        geoRegionsConfig.push({
          name: prov,
          itemStyle: {
            areaColor: "#ebd4c5",
            borderColor: "#c96b52",
            borderWidth: 1.5,
            shadowColor: "rgba(201, 107, 82, 0.16)",
            shadowBlur: 10,
          },
          label: {
            show: true,
            color: "#8c3f2b",
            fontSize: 11,
            fontWeight: 600,
          },
        });
      } else {
        geoRegionsConfig.push({
          name: prov,
          itemStyle: {
            ...(hasData ? {} : { areaColor: "#f6f3eb" }),
            borderColor: "#cfc6b5",
            borderWidth: 0.9,
          },
          label: {
            show: !selectedRegion,
            color: "#5f6e66",
            fontSize: 10,
            formatter: () => CHINA_PROVINCE_SHORT[prov] || prov,
          },
        });
      }
    }

    // If a foreign country is selected, softly highlight all its Admin-1 provinces!
    if (selectedRegion && !chinaProvinceSet.has(selectedRegion)) {
      const feats = countryFeaturesCache.get(selectedRegion) || [];
      for (const feat of feats) {
        const hasCity = admin1CityMap.has(feat.name);
        geoRegionsConfig.push({
          name: feat.name,
          itemStyle: {
            areaColor: hasCity ? "#e6cab8" : "#f2e4d8",
            borderColor: "#cf8c76",
            borderWidth: 0.9,
          },
        });
      }
    }

    const scatterData = displayedCities.map((city) => {
      const isSelected =
        selectedCity === city.city &&
        (!selectedRegion ||
          city.province === selectedRegion ||
          city.country === selectedRegion);
      return {
        name: city.city,
        value: [city.longitude, city.latitude, city.dish_count],
        cityObj: city,
        symbolSize: bubbleSize(city.dish_count, Boolean(selectedRegion)),
        itemStyle: {
          color: isSelected ? "#b84f34" : "#d17358",
          borderColor: "#fcfaf5",
          borderWidth: isSelected ? 2.4 : 1.6,
          shadowBlur: isSelected ? 12 : 6,
          shadowColor: "rgba(209, 115, 88, 0.35)",
        },
        label: {
          show: Boolean(selectedRegion),
          formatter: `${city.city}`,
          position: "top" as const,
          distance: 5,
          color: "#3d3a35",
          fontSize: 11,
          fontWeight: 600,
          backgroundColor: "rgba(252, 250, 245, 0.9)",
          borderColor: "rgba(209, 115, 88, 0.25)",
          borderWidth: 1,
          borderRadius: 999,
          padding: [2, 6],
        },
      };
    });

    const option: echarts.EChartsOption = {
      animationDurationUpdate: 420,
      animationEasingUpdate: "cubicOut",
      tooltip: {
        trigger: "item",
        confine: true,
        backgroundColor: "rgba(255, 253, 249, 0.96)",
        borderColor: "#e4ddd0",
        borderWidth: 1,
        padding: [9, 13],
        textStyle: {
          color: "#2b332f",
          fontSize: 12,
        },
        extraCssText:
          "border-radius: 12px; box-shadow: 0 8px 24px rgba(40, 50, 44, 0.09); max-width: 240px;",
        formatter: (params: unknown) => {
          const p = params as {
            seriesType?: string;
            name?: string;
            value?: number | [number, number, number];
            data?: {
              cityObj?: MapCityBubble;
              top_cuisines?: string[];
              countryName?: string;
              countryTotal?: number;
            };
          };
          if (p.seriesType === "effectScatter" || p.seriesType === "scatter") {
            const c = p.data?.cityObj;
            if (!c) return "";
            const samples = c.sample_dishes.length
              ? `<div style="margin-top:4px;color:#747d77;font-size:11px;">${escapeHtml(c.sample_dishes.join(" · "))}</div>`
              : "";
            const prefix =
              c.province && c.province !== c.city
                ? `${escapeHtml(c.province)} · `
                : "";
            return `
              <div style="font-weight:600;color:#2b3a33;">${prefix}${escapeHtml(c.city)}</div>
              <div style="margin-top:2px;font-size:11px;color:#5a665f;">${c.dish_count} 道菜谱</div>
              ${samples}
            `;
          }

          const featName = String(p.name || "");
          if (!featName || featName === "南海诸岛线") return "";
          const meta = featureMetaCache.get(featName);

          if (meta && meta.kind === "china_province") {
            const count =
              typeof p.value === "number" && !Number.isNaN(p.value) ? p.value : 0;
            if (count === 0) {
              return `<div style="font-weight:600;color:#2b3a33;">${escapeHtml(featName)}</div><div style="margin-top:2px;font-size:11px;color:#8a918c;">暂未收录</div>`;
            }
            const cuisines = (p.data?.top_cuisines || []).slice(0, 3);
            return `
              <div style="font-weight:600;color:#2b3a33;">${escapeHtml(featName)}</div>
              <div style="margin-top:2px;font-size:11px;color:#5a665f;">${count} 道菜谱${cuisines.length ? ` · ${escapeHtml(cuisines.join(" / "))}` : ""}</div>
            `;
          }

          // Foreign Admin-1 province/state tooltip
          const countryName = meta?.country || p.data?.countryName || featName;
          const countryReg = regionLookup.get(countryName);
          const matchedBucket = admin1CityMap.get(featName);
          if (matchedBucket && matchedBucket.count > 0) {
            return `
              <div style="font-weight:600;color:#2b3a33;">${escapeHtml(featName)}</div>
              <div style="margin-top:2px;font-size:11px;color:#5a665f;">当地 ${matchedBucket.count} 道 · ${escapeHtml(countryName)}共 ${countryReg?.dish_count ?? matchedBucket.count} 道</div>
            `;
          }
          if (countryReg && countryReg.dish_count > 0) {
            return `
              <div style="font-weight:600;color:#2b3a33;">${escapeHtml(featName)}</div>
              <div style="margin-top:2px;font-size:11px;color:#5a665f;">${escapeHtml(countryName)}共收录 ${countryReg.dish_count} 道菜谱</div>
            `;
          }
          return `<div style="font-weight:600;color:#2b3a33;">${escapeHtml(featName)}</div><div style="margin-top:2px;font-size:11px;color:#8a918c;">暂未收录</div>`;
        },
      },
      visualMap: {
        show: false,
        type: "piecewise",
        seriesIndex: 0,
        pieces: [
          { min: 350, color: "#93b9a1" },
          { min: 120, max: 349, color: "#b0ceb9" },
          { min: 40, max: 119, color: "#c9dfd0" },
          { min: 10, max: 39, color: "#dfece2" },
          { min: 1, max: 9, color: "#eef4ef" },
          { max: 0, color: "#f4f1ea" },
        ],
      },
      geo: {
        map: MAP_NAME,
        roam: isTouchViewport ? "move" : true,
        center: cameraTarget.center,
        zoom: cameraTarget.zoom,
        scaleLimit: { min: 1, max: 14 },
        itemStyle: {
          areaColor: "#f4f1ea",
          borderColor: "#dfd8ca",
          borderWidth: 0.55,
        },
        emphasis: {
          itemStyle: {
            areaColor: "#f1e4d4",
            borderColor: "#cc8168",
            borderWidth: 1.1,
          },
          label: {
            show: true,
            color: "#7a4433",
            fontSize: 10,
            fontWeight: 600,
            formatter: (p: { name: string }) => {
              const m = featureMetaCache.get(p.name);
              if (m?.kind === "china_province") {
                return CHINA_PROVINCE_SHORT[p.name] || p.name;
              }
              return m?.short || p.name;
            },
          },
        },
        label: {
          show: false,
        },
        regions: geoRegionsConfig,
      },
      series: [
        {
          name: "风味分布",
          type: "map",
          geoIndex: 0,
          data: mapSeriesData,
        },
        {
          name: "城市热点",
          type: selectedRegion ? "effectScatter" : "scatter",
          coordinateSystem: "geo",
          rippleEffect: {
            brushType: "stroke",
            scale: 2.4,
            period: 4.5,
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
      const featName = String(params.name || "").trim();
      if (!featName || featName === "南海诸岛线") return;

      const meta = featureMetaCache.get(featName);
      if (!meta || meta.kind === "china_province") {
        onSelectRegion(featName);
        return;
      }

      // Clicked a foreign Admin-1 province/state:
      // If that province has exact matched cities, jump straight to its top city; otherwise select parent country!
      const bucket = admin1CityMap.get(featName);
      if (bucket && bucket.cities.length === 1) {
        onSelectCity(bucket.cities[0]);
      } else {
        onSelectRegion(meta.country || featName);
      }
    };

    chart.off("click");
    chart.on("click", handleClick as never);
  }, [
    admin1CityMap,
    cameraTarget,
    displayedCities,
    isTouchViewport,
    mapReady,
    onSelectCity,
    onSelectRegion,
    regionLookup,
    regions,
    selectedCity,
    selectedRegion,
  ]);

  const adjustZoom = useCallback((factor: number) => {
    const chart = chartRef.current;
    if (!chart) return;
    const opt = chart.getOption() as { geo?: Array<{ zoom?: number }> };
    const currentZoom = opt.geo?.[0]?.zoom ?? DEFAULT_CHINA_CAMERA.zoom;
    const nextZoom = Math.max(
      1,
      Math.min(14, Number((currentZoom * factor).toFixed(2))),
    );
    chart.setOption({ geo: [{ zoom: nextZoom }] });
  }, []);

  const focusWorld = useCallback(() => {
    onResetSelection();
    const chart = chartRef.current;
    if (!chart) return;
    chart.setOption({ geo: [WORLD_OVERVIEW_CAMERA] });
  }, [onResetSelection]);

  const resetToChina = useCallback(() => {
    onResetSelection();
    const chart = chartRef.current;
    if (!chart) return;
    chart.setOption({ geo: [DEFAULT_CHINA_CAMERA] });
  }, [onResetSelection]);

  return (
    <div className="relative h-[56vh] min-h-[440px] w-full overflow-hidden rounded-2xl border border-[#e3ddd0] bg-gradient-to-br from-[#f3f6f7] via-[#f6f6f2] to-[#f8f5ee] lg:h-[calc(100vh-205px)] lg:min-h-[580px]">
      <div ref={containerRef} className="h-full w-full" />

      {(selectedRegion || selectedCity) && (
        <div className="absolute left-3.5 top-3.5 inline-flex items-center gap-1.5 rounded-full border border-[#e3ddd0] bg-[#fffdf9]/95 px-3.5 py-1.5 text-xs text-ink shadow-sm backdrop-blur">
          <button
            type="button"
            onClick={resetToChina}
            className="text-ink-muted transition hover:text-forest"
          >
            全图
          </button>
          {selectedRegion && (
            <>
              <span className="text-ink-muted/50">/</span>
              <button
                type="button"
                onClick={() => onSelectRegion(selectedRegion)}
                className={`transition hover:text-forest ${
                  !selectedCity ? "font-semibold text-terracotta" : "text-ink-muted"
                }`}
              >
                {selectedRegion}
              </button>
            </>
          )}
          {selectedCity && (
            <>
              <span className="text-ink-muted/50">/</span>
              <span className="font-semibold text-terracotta">{selectedCity}</span>
            </>
          )}
        </div>
      )}

      <div className="absolute bottom-3.5 right-3.5 flex flex-col gap-1.5">
        <button
          type="button"
          onClick={() => adjustZoom(1.4)}
          title="放大"
          aria-label="放大"
          className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#e3ddd0] bg-[#fffdf9]/95 text-ink-muted shadow-sm transition hover:border-forest hover:text-forest"
        >
          <Plus className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={() => adjustZoom(0.7)}
          title="缩小"
          aria-label="缩小"
          className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#e3ddd0] bg-[#fffdf9]/95 text-ink-muted shadow-sm transition hover:border-forest hover:text-forest"
        >
          <Minus className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={focusWorld}
          title="查看全球"
          aria-label="查看全球"
          className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#e3ddd0] bg-[#fffdf9]/95 text-ink-muted shadow-sm transition hover:border-forest hover:text-forest"
        >
          <Globe2 className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={resetToChina}
          title="回到中国视角"
          aria-label="回到中国视角"
          className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#e3ddd0] bg-[#fffdf9]/95 text-ink-muted shadow-sm transition hover:border-terracotta hover:text-terracotta"
        >
          <RotateCcw className="h-3.5 w-3.5" />
        </button>
      </div>

      {(!mapReady || mapError) && (
        <div className="absolute inset-0 flex items-center justify-center bg-[#f6f5f0]/80 backdrop-blur-sm">
          <div className="rounded-2xl border border-[#e3ddd0] bg-[#fffdf9] px-5 py-3 text-xs text-ink-muted shadow-sm">
            {mapError ? "底图加载失败，请刷新重试。" : "正在加载全球省界底图…"}
          </div>
        </div>
      )}
    </div>
  );
}
