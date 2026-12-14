"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { Paginated, RecipeCard, StatsOverview } from "@/lib/types";

const DIFFICULTIES = ["", "简单", "中等", "进阶"];

export default function RecipesPage() {
  const [query, setQuery] = useState("");
  const [activeTag, setActiveTag] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [maxMinutes, setMaxMinutes] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Paginated<RecipeCard> | null>(null);
  const [tags, setTags] = useState<{ name: string; count: number }[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<StatsOverview>("/stats")
      .then((s) => setTags(s.tags || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    const params = new URLSearchParams({
      page: String(page),
      page_size: "12",
    });
    if (query.trim()) params.set("q", query.trim());
    if (activeTag) params.set("tag", activeTag);
    if (difficulty) params.set("difficulty", difficulty);
    if (maxMinutes) params.set("max_minutes", maxMinutes);

    apiFetch<Paginated<RecipeCard>>(`/recipes?${params.toString()}`)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [query, activeTag, difficulty, maxMinutes, page]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-[0.18em] text-forest">CURATED LIBRARY</p>
          <h1 className="mt-1 font-serif text-3xl font-bold text-ink">全部菜谱</h1>
        </div>
        <p className="text-sm text-ink-muted">
          共 <strong className="text-forest">{data?.total ?? "—"}</strong> 道已审核做法
        </p>
      </div>

      <div className="paper-card space-y-4 p-4 sm:p-5">
        <div className="grid gap-3 md:grid-cols-4">
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="搜菜名、别名、食材（如 番茄 鸡蛋）"
            className="md:col-span-2 rounded-xl border border-[#d8cebc] bg-paper px-4 py-2.5 text-sm outline-none focus:border-forest"
          />
          <select
            value={difficulty}
            onChange={(e) => {
              setDifficulty(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#d8cebc] bg-paper px-3 py-2.5 text-sm outline-none focus:border-forest"
          >
            {DIFFICULTIES.map((d) => (
              <option key={d || "all"} value={d}>
                {d ? `难度：${d}` : "全部难度"}
              </option>
            ))}
          </select>
          <select
            value={maxMinutes}
            onChange={(e) => {
              setMaxMinutes(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#d8cebc] bg-paper px-3 py-2.5 text-sm outline-none focus:border-forest"
          >
            <option value="">不限耗时</option>
            <option value="15">15 分钟内快手</option>
            <option value="30">30 分钟内</option>
            <option value="60">1 小时内</option>
          </select>
        </div>

        {tags.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setActiveTag("");
                setPage(1);
              }}
              className={`rounded-full px-3 py-1 text-xs transition ${
                activeTag === ""
                  ? "bg-forest text-paper"
                  : "bg-paper-warm text-ink-muted hover:text-ink"
              }`}
            >
              全部标签
            </button>
            {tags.slice(0, 14).map((t) => (
              <button
                key={t.name}
                type="button"
                onClick={() => {
                  setActiveTag(activeTag === t.name ? "" : t.name);
                  setPage(1);
                }}
                className={`rounded-full px-3 py-1 text-xs transition ${
                  activeTag === t.name
                    ? "bg-forest text-paper"
                    : "bg-paper-warm text-ink-muted hover:text-ink"
                }`}
              >
                {t.name} ({t.count})
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-terracotta/40 bg-terracotta-soft p-4 text-sm text-terracotta">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="paper-card h-56 animate-pulse p-5" />
          ))}
        </div>
      ) : data && data.items.length > 0 ? (
        <>
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {data.items.map((recipe) => (
              <Link
                key={recipe.id}
                href={`/recipes/${recipe.slug}`}
                className="paper-card group flex flex-col justify-between p-5 hover:-translate-y-0.5 hover:border-forest/50 hover:shadow-soft"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-paper-warm text-2xl">
                      {recipe.icon}
                    </span>
                    <span className="rounded-full bg-forest-mist px-2.5 py-0.5 text-xs font-medium text-forest">
                      {recipe.cuisine}
                    </span>
                  </div>
                  <h2 className="mt-4 font-serif text-lg font-bold text-ink group-hover:text-forest">
                    {recipe.name}
                    {recipe.variant_name && recipe.variant_name !== "经典" && (
                      <span className="ml-2 text-xs font-normal text-ink-muted">
                        · {recipe.variant_name}
                      </span>
                    )}
                  </h2>
                  <p className="mt-1.5 line-clamp-2 text-sm text-ink-muted">{recipe.summary}</p>
                </div>

                <div className="mt-4 space-y-2 border-t border-[#ece4d5] pt-3">
                  <div className="flex items-center justify-between text-xs text-ink-muted">
                    <span>⏱ {recipe.time_minutes} 分钟</span>
                    <span>难度：{recipe.difficulty}</span>
                    <span>{recipe.servings} 人份</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {recipe.tags.slice(0, 4).map((t) => (
                      <span
                        key={t}
                        className="rounded-md bg-paper-warm px-2 py-0.5 text-[11px] text-ink-muted"
                      >
                        #{t}
                      </span>
                    ))}
                  </div>
                </div>
              </Link>
            ))}
          </div>

          <div className="flex items-center justify-center gap-3 pt-4">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="btn-quiet"
            >
              上一页
            </button>
            <span className="text-sm text-ink-muted">第 {page} 页</span>
            <button
              type="button"
              disabled={!data.has_more}
              onClick={() => setPage((p) => p + 1)}
              className="btn-quiet"
            >
              下一页
            </button>
          </div>
        </>
      ) : (
        <div className="paper-card p-10 text-center text-sm text-ink-muted">
          没有找到符合条件的菜谱，试试清空关键词或放宽筛选条件。
        </div>
      )}
    </div>
  );
}
