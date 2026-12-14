"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { Paginated, RecipeCard, StatsOverview } from "@/lib/types";

const DIFFICULTIES = ["", "简单", "中等", "进阶"];

const PLACEHOLDER_GRADIENTS = [
  "from-[#dce8e0] via-[#edf3ec] to-[#f7f0e3]",
  "from-[#f2dfd4] via-[#f7ebe2] to-[#f8f3ea]",
  "from-[#e8e3cf] via-[#f3efe1] to-[#faf6ed]",
  "from-[#dce6eb] via-[#ebf2f5] to-[#f6f3ec]",
];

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
          <p className="mt-1 text-sm text-ink-muted">
            每一道菜谱都包含结构化食材清单、保姆级火候与判据步骤。
          </p>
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
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="paper-card h-80 animate-pulse overflow-hidden" />
          ))}
        </div>
      ) : data && data.items.length > 0 ? (
        <>
          <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {data.items.map((recipe, idx) => (
              <Link
                key={recipe.id}
                href={`/recipes/${recipe.slug}`}
                className="paper-card group flex flex-col overflow-hidden hover:-translate-y-1 hover:border-forest/50 hover:shadow-soft"
              >
                <div className="relative aspect-[16/10] w-full overflow-hidden bg-paper-warm">
                  {recipe.cover_url ? (
                    <img
                      src={recipe.cover_url}
                      alt={recipe.name}
                      loading="lazy"
                      className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
                    />
                  ) : (
                    <div
                      className={`flex h-full w-full flex-col items-center justify-center bg-gradient-to-br ${
                        PLACEHOLDER_GRADIENTS[idx % PLACEHOLDER_GRADIENTS.length]
                      }`}
                    >
                      <span className="text-5xl drop-shadow-sm transition duration-300 group-hover:scale-110">
                        {recipe.icon}
                      </span>
                      <span className="mt-2 text-[11px] tracking-widest text-ink-muted/80">
                        {recipe.cuisine}
                      </span>
                    </div>
                  )}

                  <div className="absolute left-3 top-3 flex items-center gap-1.5">
                    <span className="rounded-full bg-forest/90 px-2.5 py-0.5 text-[11px] font-medium text-paper backdrop-blur-sm">
                      {recipe.cuisine}
                    </span>
                    {recipe.review_score >= 90 && (
                      <span className="rounded-full bg-paper/90 px-2 py-0.5 text-[11px] font-semibold text-forest backdrop-blur-sm">
                        ★ {recipe.review_score}
                      </span>
                    )}
                  </div>
                  <span className="absolute bottom-3 right-3 rounded-full bg-ink/75 px-2.5 py-0.5 text-[11px] text-paper backdrop-blur-sm">
                    ⏱ {recipe.time_minutes} 分钟
                  </span>
                </div>

                <div className="flex flex-1 flex-col justify-between p-5">
                  <div>
                    <h2 className="font-serif text-lg font-bold text-ink group-hover:text-forest">
                      {recipe.name}
                      {recipe.variant_name && recipe.variant_name !== "经典" && (
                        <span className="ml-2 text-xs font-normal text-ink-muted">
                          · {recipe.variant_name}
                        </span>
                      )}
                    </h2>
                    <p className="mt-1.5 line-clamp-2 text-sm leading-relaxed text-ink-muted">
                      {recipe.summary}
                    </p>
                  </div>

                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#ece4d5] pt-3 text-xs text-ink-muted">
                    <div className="flex flex-wrap gap-1.5">
                      {recipe.tags.slice(0, 3).map((t) => (
                        <span
                          key={t}
                          className="rounded-md bg-paper-warm px-2 py-0.5 text-[11px] text-ink-muted"
                        >
                          #{t}
                        </span>
                      ))}
                    </div>
                    <span>
                      {recipe.difficulty} · {recipe.servings}人份
                    </span>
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
