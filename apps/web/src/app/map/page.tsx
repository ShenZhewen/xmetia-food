"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import {
  formatMarkerLabel,
  geometryToSvgPath,
  isChinaFeature,
  isWithinMapBounds,
  MAP_VIEWBOX,
  placeMapLabels,
  projectToMap,
  type CountryFeatureCollection,
  type FlavorMapView,
} from "@/lib/flavor-map";
import type { MapRegionMarker, MapRegionsResponse } from "@/lib/types";

const PRECISION_LABEL: Record<string, string> = {
  city: "城市坐标",
  province: "省域风味",
  national: "全国流传",
};

const GRID_ROWS = [112, 224, 336, 448];
const GRID_COLUMNS = [150, 300, 450, 600, 750];

function regionButtonLabel(marker: MapRegionMarker, view: FlavorMapView): string {
  const province = marker.province.trim();
  const city = marker.city.trim();
  const region =
    province && city && province !== city ? `${province} · ${city}` : province || city;
  const country =
    view === "world" && marker.country && marker.country !== region
      ? `${marker.country} · `
      : "";
  return `${country}${region} (${marker.dish_count})`;
}

export default function FlavorMapPage() {
  const [data, setData] = useState<MapRegionsResponse | null>(null);
  const [geoData, setGeoData] = useState<CountryFeatureCollection | null>(null);
  const [view, setView] = useState<FlavorMapView>("china");
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [geoError, setGeoError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<MapRegionsResponse>("/map/regions")
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setLoadError(false);
      })
      .catch(() => {
        if (!cancelled) setLoadError(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetch("/data/countries.geo.json", { cache: "force-cache" })
      .then((res) => {
        if (!res.ok) throw new Error(`GeoJSON HTTP ${res.status}`);
        return res.json() as Promise<CountryFeatureCollection>;
      })
      .then((collection) => {
        if (!cancelled) {
          setGeoData(collection);
          setGeoError(false);
        }
      })
      .catch(() => {
        if (!cancelled) setGeoError(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const visibleMarkers = useMemo(
    () =>
      (data?.markers || []).filter((marker) =>
        isWithinMapBounds(marker.latitude, marker.longitude, view),
      ),
    [data, view],
  );

  useEffect(() => {
    if (visibleMarkers.length === 0) {
      setSelectedId("");
      return;
    }
    if (!visibleMarkers.some((marker) => marker.id === selectedId)) {
      setSelectedId(visibleMarkers[0].id);
    }
  }, [selectedId, visibleMarkers]);

  const selected: MapRegionMarker | null = useMemo(
    () =>
      visibleMarkers.find((marker) => marker.id === selectedId) ||
      visibleMarkers[0] ||
      null,
    [selectedId, visibleMarkers],
  );

  const labelPlacements = useMemo(
    () =>
      placeMapLabels(
        visibleMarkers.map((marker) => {
          const point = projectToMap(marker.latitude, marker.longitude, view);
          return {
            id: marker.id,
            x: point.x,
            y: point.y,
            text: formatMarkerLabel(marker, view),
            priority: marker.id === selected?.id,
          };
        }),
      ),
    [selected?.id, view, visibleMarkers],
  );

  const countries = useMemo(
    () =>
      (geoData?.features || [])
        .map((feature, index) => ({
          key: `${feature.properties?.ISO_A2 || feature.properties?.ADMIN || "country"}-${index}`,
          path: geometryToSvgPath(feature.geometry, view),
          china: isChinaFeature(feature),
        }))
        .filter((country) => country.path),
    [geoData, view],
  );

  const mapTitle = view === "china" ? "中国风味坐标" : "世界风味坐标";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-[0.18em] text-forest">FLAVOR ATLAS</p>
          <h1 className="mt-1 font-serif text-3xl font-bold text-ink">风味地图</h1>
          <p className="mt-1 text-sm text-ink-muted">
            严格区分城市坐标、省域风味与全国流传，不把家常菜硬归为单一产地。
          </p>
        </div>
        <p className="text-sm text-ink-muted">
          已考据入图{" "}
          <strong className="text-forest">{data?.total_mapped_dishes ?? "—"}</strong>{" "}
          道菜品
        </p>
      </div>

      {loading ? (
        <div className="paper-card h-96 animate-pulse" />
      ) : loadError || !data ? (
        <div className="paper-card flex min-h-80 flex-col items-center justify-center p-8 text-center">
          <p className="font-serif text-xl font-bold text-ink">风味坐标暂时没有加载出来</p>
          <p className="mt-2 text-sm text-ink-muted">请刷新页面重试，或稍后再来查看。</p>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="paper-card p-5 lg:col-span-7">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="text-[11px] font-medium tracking-[0.16em] text-forest">
                  MAP EXPLORER
                </p>
                <h2 className="mt-1 font-serif text-2xl font-bold text-ink">{mapTitle}</h2>
              </div>
              <div
                className="inline-flex rounded-full bg-paper-warm p-1"
                role="group"
                aria-label="地图范围"
              >
                <button
                  type="button"
                  aria-pressed={view === "china"}
                  onClick={() => setView("china")}
                  className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
                    view === "china"
                      ? "bg-forest text-paper shadow-soft"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  中国
                </button>
                <button
                  type="button"
                  aria-pressed={view === "world"}
                  onClick={() => setView("world")}
                  className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
                    view === "world"
                      ? "bg-forest text-paper shadow-soft"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  世界
                </button>
              </div>
            </div>

            <div className="relative overflow-hidden rounded-xl border border-[#d8e1d9] bg-gradient-to-br from-[#eef3ed] to-[#f7f2e7]">
              <svg
                viewBox={`0 0 ${MAP_VIEWBOX.width} ${MAP_VIEWBOX.height}`}
                className="block aspect-[3/2] w-full"
                role="img"
                aria-label={view === "china" ? "中国风味坐标分布图" : "世界风味坐标分布图"}
              >
                <defs>
                  <linearGradient id="flavor-map-ocean" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stopColor="#edf3ed" />
                    <stop offset="100%" stopColor="#f7f0e2" />
                  </linearGradient>
                  <clipPath id="flavor-map-clip">
                    <rect width={MAP_VIEWBOX.width} height={MAP_VIEWBOX.height} />
                  </clipPath>
                </defs>

                <rect
                  width={MAP_VIEWBOX.width}
                  height={MAP_VIEWBOX.height}
                  fill="url(#flavor-map-ocean)"
                />

                <g
                  clipPath="url(#flavor-map-clip)"
                  stroke="#bccbc0"
                  strokeWidth="0.8"
                  strokeDasharray="5 6"
                  opacity="0.58"
                  aria-hidden="true"
                >
                  {GRID_ROWS.map((y) => (
                    <line key={`row-${y}`} x1="0" y1={y} x2={MAP_VIEWBOX.width} y2={y} />
                  ))}
                  {GRID_COLUMNS.map((x) => (
                    <line key={`column-${x}`} x1={x} y1="0" x2={x} y2={MAP_VIEWBOX.height} />
                  ))}
                </g>

                {countries.length > 0 && (
                  <g clipPath="url(#flavor-map-clip)" aria-hidden="true">
                    {countries.map((country) => (
                      <path
                        key={country.key}
                        d={country.path}
                        fill={country.china ? "#d8bf8f" : "#eef2e9"}
                        stroke={country.china ? "#8f7650" : "#9eb0a4"}
                        strokeWidth={country.china ? "1.25" : "0.9"}
                        vectorEffect="non-scaling-stroke"
                        fillRule="evenodd"
                      />
                    ))}
                  </g>
                )}

                {countries.length === 0 && (
                  <text
                    x={MAP_VIEWBOX.width / 2}
                    y={MAP_VIEWBOX.height / 2}
                    textAnchor="middle"
                    className="fill-ink-muted text-[13px]"
                  >
                    {geoError ? "国家边界底图暂时不可用" : "正在加载国家边界…"}
                  </text>
                )}

                <g clipPath="url(#flavor-map-clip)">
                  {visibleMarkers.map((marker) => {
                    const { x, y } = projectToMap(marker.latitude, marker.longitude, view);
                    const active = selected?.id === marker.id;
                    const label = formatMarkerLabel(marker, view);
                    const placement = labelPlacements.get(marker.id);
                    const showLabel = view === "china" || active;
                    return (
                      <g
                        key={marker.id}
                        role="button"
                        tabIndex={0}
                        aria-label={`查看 ${formatMarkerLabel(marker, view, { includeCount: false })}，${marker.dish_count} 道菜`}
                        onClick={() => setSelectedId(marker.id)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            setSelectedId(marker.id);
                          }
                        }}
                        className="cursor-pointer outline-none"
                      >
                        <circle
                          cx={x}
                          cy={y}
                          r={active ? 19 : 13}
                          fill={active ? "#c2593f" : "#183f32"}
                          fillOpacity={active ? 0.22 : 0.14}
                        />
                        <circle
                          cx={x}
                          cy={y}
                          r={active ? 8.5 : 6.5}
                          fill={active ? "#c2593f" : "#183f32"}
                          stroke="#fcfaf5"
                          strokeWidth="2.2"
                        />
                        {showLabel && (
                          <text
                            x={placement?.x ?? x}
                            y={placement?.y ?? y - 19}
                            textAnchor={placement?.textAnchor ?? "middle"}
                            className="pointer-events-none select-none fill-ink text-[12px] font-semibold"
                            stroke="#fcfaf5"
                            strokeWidth="4"
                            paintOrder="stroke"
                          >
                            {label}
                          </text>
                        )}
                        {view === "world" && !active && <title>{label}</title>}
                      </g>
                    );
                  })}
                </g>
              </svg>

              {visibleMarkers.length === 0 && (
                <div className="absolute inset-0 flex items-center justify-center bg-paper/55 px-6 text-center">
                  <p className="rounded-full bg-paper-card/95 px-4 py-2 text-sm text-ink-muted shadow-soft">
                    当前地图范围暂无风味坐标，试试切换到{view === "china" ? "世界" : "中国"}地图。
                  </p>
                </div>
              )}
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
              <span>
                当前显示 <strong className="text-ink">{visibleMarkers.length}</strong> 个风味坐标
                {" · "}
                {data.total_mapped_dishes} 道菜品
              </span>
              <span className="inline-flex items-center gap-3">
                <span className="inline-flex items-center gap-1.5">
                  <i className="h-2 w-2 rounded-full bg-terracotta" aria-hidden="true" />
                  当前选中
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <i className="h-2 w-2 rounded-full bg-forest" aria-hidden="true" />
                  可探索
                </span>
              </span>
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              {visibleMarkers.map((marker) => (
                <button
                  key={marker.id}
                  type="button"
                  onClick={() => setSelectedId(marker.id)}
                  aria-pressed={selected?.id === marker.id}
                  className={`rounded-full px-3 py-1.5 text-xs transition ${
                    selected?.id === marker.id
                      ? "bg-forest text-paper shadow-soft"
                      : "bg-paper-warm text-ink-muted hover:text-ink"
                  }`}
                >
                  {regionButtonLabel(marker, view)}
                </button>
              ))}
            </div>
          </div>

          <div className="paper-card p-6 lg:col-span-5">
            {selected ? (
              <div className="space-y-4">
                <div>
                  <span className="rounded-full bg-forest-mist px-2.5 py-0.5 text-xs font-medium text-forest">
                    {PRECISION_LABEL[selected.precision] || selected.precision}
                  </span>
                  <h2 className="mt-2 font-serif text-2xl font-bold text-ink">
                    {selected.province} · {selected.city}
                  </h2>
                  {selected.note && (
                    <p className="mt-1 text-xs leading-relaxed text-ink-muted">{selected.note}</p>
                  )}
                </div>

                <div className="space-y-3">
                  {selected.dishes.map((dish) => (
                    <Link
                      key={dish.dish_id}
                      href={`/recipes/${dish.primary_recipe_slug}`}
                      className="block rounded-xl border border-[#e6decb] bg-paper p-3.5 transition hover:border-forest"
                    >
                      <div className="flex items-center justify-between gap-3">
                        <strong className="font-serif text-base text-ink">
                          {dish.icon} {dish.name}
                        </strong>
                        <span className="shrink-0 text-xs text-forest">
                          {dish.time_minutes} 分钟 · {dish.variant_count} 种做法
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs text-ink-muted">{dish.summary}</p>
                    </Link>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-sm text-ink-muted">当前范围暂无已考据入图的地域菜谱。</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
