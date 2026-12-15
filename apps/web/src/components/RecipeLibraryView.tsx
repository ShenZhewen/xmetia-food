"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  Clock,
  MapPin,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Paginated, RecipeCard, StatsOverview } from "@/lib/types";

const DIFFICULTIES = ["", "简单", "中等", "进阶"];

const PLACEHOLDER_GRADIENTS = [
  "from-[#dce8e0] via-[#edf3ec] to-[#f7f0e3]",
  "from-[#f2dfd4] via-[#f7ebe2] to-[#f8f3ea]",
  "from-[#e8e3cf] via-[#f3efe1] to-[#faf6ed]",
  "from-[#dce6eb] via-[#ebf2f5] to-[#f6f3ec]",
];

const PLACEHOLDER_ASPECTS = [
  "aspect-[3/4]",
  "aspect-[4/5]",
  "aspect-square",
  "aspect-[4/3]",
];

export function RecipeLibraryView() {
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [tagDropdownOpen, setTagDropdownOpen] = useState(false);
  const [tagSearch, setTagSearch] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [maxMinutes, setMaxMinutes] = useState("");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<RecipeCard[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [tags, setTags] = useState<{ name: string; count: number }[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");

  const dropdownRef = useRef<HTMLDivElement | null>(null);
  const loadMoreRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(query.trim());
      setPage(1);
    }, 240);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    apiFetch<StatsOverview>("/stats")
      .then((s) => setTags(s.tags || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node)
      ) {
        setTagDropdownOpen(false);
      }
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setTagDropdownOpen(false);
    }
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const selectedTagsKey = selectedTags.join("|");

  useEffect(() => {
    let cancelled = false;
    if (page === 1) {
      setLoading(true);
    } else {
      setLoadingMore(true);
    }
    setError("");

    const params = new URLSearchParams({
      page: String(page),
      page_size: "20",
    });
    if (debouncedQuery) params.set("q", debouncedQuery);
    for (const t of selectedTags) {
      params.append("tags", t);
    }
    if (difficulty) params.set("difficulty", difficulty);
    if (maxMinutes) params.set("max_minutes", maxMinutes);

    apiFetch<Paginated<RecipeCard>>(`/recipes?${params.toString()}`)
      .then((res) => {
        if (cancelled) return;
        setTotal(res.total);
        setHasMore(res.has_more);
        setItems((prev) => {
          if (page === 1) return res.items;
          const seen = new Set(prev.map((r) => r.id));
          return [...prev, ...res.items.filter((r) => !seen.has(r.id))];
        });
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
          setLoadingMore(false);
        }
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedQuery, selectedTagsKey, difficulty, maxMinutes, page]);

  useEffect(() => {
    const sentinel = loadMoreRef.current;
    if (!sentinel || !hasMore || loading || loadingMore) return;

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          setPage((p) => p + 1);
        }
      },
      { rootMargin: "320px 0px" },
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [hasMore, loading, loadingMore]);

  const filteredDropdownTags = useMemo(() => {
    const kw = tagSearch.trim().toLowerCase();
    if (!kw) return tags;
    return tags.filter((t) => t.name.toLowerCase().includes(kw));
  }, [tagSearch, tags]);

  function toggleTag(tagName: string) {
    setSelectedTags((prev) =>
      prev.includes(tagName)
        ? prev.filter((t) => t !== tagName)
        : [...prev, tagName],
    );
    setPage(1);
  }

  function clearAllFilters() {
    setQuery("");
    setDebouncedQuery("");
    setSelectedTags([]);
    setDifficulty("");
    setMaxMinutes("");
    setPage(1);
  }

  const hasActiveFilters =
    Boolean(debouncedQuery) ||
    selectedTags.length > 0 ||
    Boolean(difficulty) ||
    Boolean(maxMinutes);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-[0.18em] text-forest">
            CURATED LIBRARY
          </p>
          <h1 className="mt-1 font-serif text-3xl font-bold text-ink">
            全部菜谱
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            每一道菜谱都包含结构化食材清单、保姆级火候与判据步骤。
          </p>
        </div>
        <p className="text-sm text-ink-muted">
          共 <strong className="text-forest">{total ?? "—"}</strong> 道已审核做法
        </p>
      </div>

      {/* Compact Filter Bar with Multi-Select Tag Dropdown */}
      <div className="paper-card space-y-3 p-4 sm:p-5">
        <div className="grid gap-3 md:grid-cols-12">
          {/* Search Input */}
          <div className="relative md:col-span-5">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜菜名、别名、食材（如 番茄 鸡蛋）"
              className="w-full rounded-xl border border-[#d8cebc] bg-paper py-2.5 pl-10 pr-4 text-sm outline-none transition focus:border-forest"
            />
          </div>

          {/* Multi-Select Tag Dropdown */}
          <div ref={dropdownRef} className="relative md:col-span-3">
            <button
              type="button"
              onClick={() => setTagDropdownOpen((open) => !open)}
              aria-expanded={tagDropdownOpen}
              className={`flex w-full items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-sm transition ${
                selectedTags.length > 0 || tagDropdownOpen
                  ? "border-forest bg-forest-mist/60 font-medium text-forest"
                  : "border-[#d8cebc] bg-paper text-ink hover:border-forest/60"
              }`}
            >
              <span className="flex items-center gap-2 truncate">
                <SlidersHorizontal className="h-4 w-4 shrink-0" />
                <span className="truncate">
                  {selectedTags.length === 0
                    ? "标签多选"
                    : `已选 ${selectedTags.length} 个标签`}
                </span>
              </span>
              <ChevronDown
                className={`h-4 w-4 shrink-0 transition-transform ${
                  tagDropdownOpen ? "rotate-180" : ""
                }`}
              />
            </button>

            {tagDropdownOpen && (
              <div className="absolute left-0 right-0 top-full z-30 mt-2 overflow-hidden rounded-2xl border border-[#d8cebc] bg-[#fcfaf5] shadow-xl sm:min-w-[280px]">
                <div className="border-b border-[#ece4d5] p-2.5">
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
                    <input
                      type="text"
                      value={tagSearch}
                      onChange={(e) => setTagSearch(e.target.value)}
                      placeholder="筛选标签…"
                      className="w-full rounded-lg border border-[#e3dac8] bg-paper py-1.5 pl-8 pr-3 text-xs outline-none focus:border-forest"
                    />
                  </div>
                </div>

                <div className="max-h-64 overflow-y-auto p-2">
                  {filteredDropdownTags.length === 0 ? (
                    <p className="py-6 text-center text-xs text-ink-muted">
                      没有匹配的标签
                    </p>
                  ) : (
                    <div className="space-y-0.5">
                      {filteredDropdownTags.map((t) => {
                        const checked = selectedTags.includes(t.name);
                        return (
                          <button
                            key={t.name}
                            type="button"
                            onClick={() => toggleTag(t.name)}
                            className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition ${
                              checked
                                ? "bg-forest-mist font-medium text-forest"
                                : "text-ink hover:bg-paper-warm"
                            }`}
                          >
                            <span className="flex items-center gap-2">
                              <span
                                className={`flex h-4 w-4 items-center justify-center rounded border ${
                                  checked
                                    ? "border-forest bg-forest text-paper"
                                    : "border-[#c9bfac] bg-paper"
                                }`}
                              >
                                {checked && <Check className="h-3 w-3" />}
                              </span>
                              <span>{t.name}</span>
                            </span>
                            <span className="text-[11px] text-ink-muted">
                              {t.count}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="flex items-center justify-between border-t border-[#ece4d5] bg-[#faf6ee] px-3 py-2 text-xs">
                  <button
                    type="button"
                    disabled={selectedTags.length === 0}
                    onClick={() => {
                      setSelectedTags([]);
                      setPage(1);
                    }}
                    className="text-ink-muted transition hover:text-terracotta disabled:opacity-40"
                  >
                    清空已选
                  </button>
                  <button
                    type="button"
                    onClick={() => setTagDropdownOpen(false)}
                    className="rounded-lg bg-forest px-3 py-1 font-medium text-paper transition hover:bg-forest/90"
                  >
                    完成
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Difficulty Select */}
          <select
            value={difficulty}
            onChange={(e) => {
              setDifficulty(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#d8cebc] bg-paper px-3 py-2.5 text-sm outline-none focus:border-forest md:col-span-2"
          >
            {DIFFICULTIES.map((d) => (
              <option key={d || "all"} value={d}>
                {d ? `难度：${d}` : "全部难度"}
              </option>
            ))}
          </select>

          {/* Max Minutes Select */}
          <select
            value={maxMinutes}
            onChange={(e) => {
              setMaxMinutes(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#d8cebc] bg-paper px-3 py-2.5 text-sm outline-none focus:border-forest md:col-span-2"
          >
            <option value="">不限耗时</option>
            <option value="15">15 分钟内快手</option>
            <option value="30">30 分钟内</option>
            <option value="60">1 小时内</option>
          </select>
        </div>

        {/* Selected Tag Chips (Only shown when user actually picked tags) */}
        {selectedTags.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            {selectedTags.map((tag) => (
              <span
                key={tag}
                className="inline-flex items-center gap-1 rounded-full bg-forest px-3 py-1 text-xs font-medium text-paper"
              >
                #{tag}
                <button
                  type="button"
                  aria-label={`移除标签 ${tag}`}
                  onClick={() => toggleTag(tag)}
                  className="rounded-full p-0.5 hover:bg-white/20"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
            {hasActiveFilters && (
              <button
                type="button"
                onClick={clearAllFilters}
                className="text-xs text-ink-muted underline-offset-2 hover:text-terracotta hover:underline"
              >
                重置全部筛选
              </button>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-terracotta/40 bg-terracotta-soft p-4 text-sm text-terracotta">
          {error}
        </div>
      )}

      {/* Masonry Waterfall Recipe Feed (Xiaohongshu-style generous card proportions) */}
      {loading ? (
        <div className="columns-1 gap-6 space-y-6 sm:columns-2 lg:columns-3">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div
              key={idx}
              className={`paper-card break-inside-avoid animate-pulse overflow-hidden rounded-2xl ${
                idx % 2 === 0 ? "h-[420px]" : "h-[340px]"
              }`}
            />
          ))}
        </div>
      ) : items.length > 0 ? (
        <>
          <div className="columns-1 gap-6 space-y-6 sm:columns-2 lg:columns-3">
            {items.map((recipe, idx) => (
              <Link
                key={recipe.id}
                href={`/recipes/${recipe.slug}`}
                className="group block break-inside-avoid overflow-hidden rounded-2xl border border-[#ece4d6] bg-paper-card transition duration-300 hover:-translate-y-1 hover:border-[#d6cab5] hover:shadow-md"
              >
                <div className="relative w-full overflow-hidden bg-paper-warm">
                  {recipe.cover_url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={recipe.cover_url}
                      alt={recipe.name}
                      loading="lazy"
                      className="block h-auto max-h-[480px] min-h-[220px] w-full object-cover transition duration-500 group-hover:scale-[1.03]"
                    />
                  ) : (
                    <div
                      className={`flex w-full flex-col items-center justify-center bg-gradient-to-br ${
                        PLACEHOLDER_ASPECTS[idx % PLACEHOLDER_ASPECTS.length]
                      } ${PLACEHOLDER_GRADIENTS[idx % PLACEHOLDER_GRADIENTS.length]}`}
                    >
                      <span className="text-6xl drop-shadow-sm transition duration-300 group-hover:scale-110">
                        {recipe.icon}
                      </span>
                      <span className="mt-3 text-xs tracking-widest text-ink-muted/80">
                        {recipe.cuisine}
                      </span>
                    </div>
                  )}

                  <span className="absolute bottom-3 right-3 inline-flex items-center gap-1 rounded-full bg-ink/65 px-2.5 py-1 text-xs font-medium text-paper backdrop-blur-sm">
                    <Clock className="h-3.5 w-3.5" />
                    {recipe.time_minutes} 分钟
                  </span>
                </div>

                <div className="space-y-2.5 px-4 py-3.5">
                  <h2 className="line-clamp-2 font-serif text-[17px] font-bold leading-snug text-ink group-hover:text-forest">
                    {recipe.name}
                    {recipe.variant_name && recipe.variant_name !== "经典" && (
                      <span className="ml-1.5 text-xs font-normal text-ink-muted">
                        · {recipe.variant_name}
                      </span>
                    )}
                  </h2>

                  <div className="flex items-center justify-between gap-2 text-xs text-ink-muted">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="shrink-0 rounded-full bg-forest-mist/80 px-2.5 py-0.5 text-[11px] font-medium text-forest">
                        {recipe.cuisine}
                      </span>
                      {recipe.location && recipe.location.city && (
                        <span className="inline-flex min-w-0 items-center gap-0.5 truncate text-[11px]">
                          <MapPin className="h-3 w-3 shrink-0 text-terracotta/80" />
                          <span className="truncate">{recipe.location.city}</span>
                        </span>
                      )}
                    </div>
                    <span className="shrink-0 text-[11px] text-ink-muted/85">
                      {recipe.review_score >= 85
                        ? `★ ${recipe.review_score}`
                        : recipe.difficulty}
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>

          <div
            ref={loadMoreRef}
            className="flex min-h-[48px] items-center justify-center pt-4"
          >
            {loadingMore ? (
              <span className="inline-flex items-center gap-2 text-xs text-ink-muted">
                <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-forest/30 border-t-forest" />
                正在加载更多菜谱…
              </span>
            ) : !hasMore ? (
              <p className="text-xs text-ink-muted">
                已展示全部 {items.length} 道匹配菜谱
              </p>
            ) : null}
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
