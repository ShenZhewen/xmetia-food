"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { MapRegionMarker, MapRegionsResponse } from "@/lib/types";

const PRECISION_LABEL: Record<string, string> = {
  city: "城市坐标",
  province: "省域风味",
  national: "全国流传",
};

function projectToSvg(lat: number, lng: number): { x: number; y: number } {
  // Simple equirectangular projection tuned for China bounds (lng 73..135, lat 18..54)
  const x = ((lng - 73) / (135 - 73)) * 560 + 20;
  const y = ((54 - lat) / (54 - 18)) * 380 + 20;
  return {
    x: Math.max(24, Math.min(576, x)),
    y: Math.max(24, Math.min(396, y)),
  };
}

export default function FlavorMapPage() {
  const [data, setData] = useState<MapRegionsResponse | null>(null);
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<MapRegionsResponse>("/map/regions")
      .then((res) => {
        setData(res);
        if (res.markers.length > 0) setSelectedId(res.markers[0].id);
      })
      .finally(() => setLoading(false));
  }, []);

  const selected: MapRegionMarker | null = useMemo(() => {
    if (!data) return null;
    return data.markers.find((m) => m.id === selectedId) || data.markers[0] || null;
  }, [data, selectedId]);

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
          已考据入图 <strong className="text-forest">{data?.total_mapped_dishes ?? "—"}</strong> 道菜品
        </p>
      </div>

      {loading ? (
        <div className="paper-card h-96 animate-pulse" />
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="paper-card p-5 lg:col-span-7">
            <svg
              viewBox="0 0 600 420"
              className="w-full rounded-xl bg-gradient-to-br from-[#eef3ed] to-[#f7f2e7]"
              role="img"
              aria-label="中国风味坐标分布图"
            >
              <g stroke="#d5ddd5" strokeWidth="1" strokeDasharray="4 4">
                <line x1="0" y1="105" x2="600" y2="105" />
                <line x1="0" y1="210" x2="600" y2="210" />
                <line x1="0" y1="315" x2="600" y2="315" />
                <line x1="150" y1="0" x2="150" y2="420" />
                <line x1="300" y1="0" x2="300" y2="420" />
                <line x1="450" y1="0" x2="450" y2="420" />
              </g>
              {data?.markers.map((marker) => {
                const { x, y } = projectToSvg(marker.latitude, marker.longitude);
                const active = selected?.id === marker.id;
                return (
                  <g
                    key={marker.id}
                    onClick={() => setSelectedId(marker.id)}
                    className="cursor-pointer"
                  >
                    <circle
                      cx={x}
                      cy={y}
                      r={active ? 18 : 13}
                      fill={active ? "#c2593f" : "#183f32"}
                      fillOpacity={active ? 0.22 : 0.14}
                    />
                    <circle
                      cx={x}
                      cy={y}
                      r={active ? 9 : 6.5}
                      fill={active ? "#c2593f" : "#183f32"}
                    />
                    <text
                      x={x}
                      y={y - 14}
                      textAnchor="middle"
                      className="fill-ink text-[11px] font-medium"
                    >
                      {marker.city === "全国流传" ? "全国流传" : marker.province.replace(/省|市/, "")} ({marker.dish_count})
                    </text>
                  </g>
                );
              })}
            </svg>

            <div className="mt-4 flex flex-wrap gap-2">
              {data?.markers.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setSelectedId(m.id)}
                  className={`rounded-full px-3 py-1 text-xs transition ${
                    selected?.id === m.id
                      ? "bg-forest text-paper"
                      : "bg-paper-warm text-ink-muted hover:text-ink"
                  }`}
                >
                  {m.province} · {m.city} ({m.dish_count})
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
                      <div className="flex items-center justify-between">
                        <strong className="font-serif text-base text-ink">
                          {dish.icon} {dish.name}
                        </strong>
                        <span className="text-xs text-forest">
                          {dish.time_minutes} 分钟 · {dish.variant_count} 种做法
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs text-ink-muted">{dish.summary}</p>
                    </Link>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-sm text-ink-muted">暂无已考据入图的地域菜谱。</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
