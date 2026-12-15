"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Coffee, Star, ThumbsDown, ThumbsUp } from "lucide-react";
import { DonateModal } from "@/components/DonateModal";
import { apiFetch } from "@/lib/api";
import type { RecipeDetail } from "@/lib/types";

const HEAT_BADGE: Record<string, { label: string; style: string }> = {
  low: { label: "🔥 小火 / 中小火", style: "bg-amber-50 text-amber-800 border-amber-200" },
  medium: { label: "🔥 中火", style: "bg-orange-50 text-orange-800 border-orange-200" },
  high: { label: "🔥 中大火 / 大火", style: "bg-red-50 text-red-800 border-red-200" },
};

function formatSourceLabel(sourceCode: string | null, referenceUrl: string | null): string {
  const code = (sourceCode || "").toLowerCase();
  if (code.includes("howtocook")) return "HowToCook 开源菜谱 (Unlicense)";
  if (code.includes("douguo")) return "豆果美食";
  if (code.includes("thewoksoflife")) return "The Woks of Life";
  if (code.includes("omnivorescookbook")) return "Omnivore's Cookbook";
  if (code.includes("redhousespice")) return "Red House Spice";
  if (code.includes("madewithlau")) return "Made With Lau（老爸厨房）";
  if (code.includes("wokandkin")) return "Wok & Kin";
  if (code.includes("bbcgoodfood")) return "BBC Good Food";
  if (code.includes("tiantiancaipu")) return "天天菜谱";
  if (code.includes("xiachufang")) return "下厨房";
  if (code.includes("epicurious")) return "Epicurious";
  if (code.includes("bonappetit")) return "Bon Appétit";
  if (code === "curated") return "灶见编辑部精选";
  if (referenceUrl) {
    try {
      const host = new URL(referenceUrl).hostname.replace(/^www\./, "");
      if (host.includes("douguo")) return "豆果美食";
      if (host.includes("xiachufang")) return "下厨房";
      return host;
    } catch {
      return sourceCode || "公开菜谱整理";
    }
  }
  return sourceCode || "灶见编辑部精选";
}

function splitCriterion(instruction: string): { main: string; criterion: string | null } {
  const match = instruction.match(/[（(]判据[：:]\s*([^）)]+)[）)]\s*$/);
  if (!match) return { main: instruction, criterion: null };
  return {
    main: instruction.slice(0, match.index).trim(),
    criterion: match[1].trim(),
  };
}

function formatDuration(seconds: number | null): string | null {
  if (!seconds || seconds <= 0) return null;
  if (seconds < 60) return `约 ${seconds} 秒`;
  const mins = Math.round((seconds / 60) * 10) / 10;
  return `约 ${mins} 分钟`;
}

const COUNTABLE_UNITS = new Set(["个", "根", "颗", "瓣", "片", "块", "只", "条", "朵"]);

function formatDynamicRef(
  quantity: number | null,
  unit: string | null,
  scale: number,
  rawNote: string | null,
): string | null {
  if (unit && COUNTABLE_UNITS.has(unit)) {
    // Only keep non-quantity prep notes (skip redundant "约X个...")
    if (!rawNote || /^约?\d/.test(rawNote.trim())) return null;
    return rawNote;
  }
  if (scale !== 1 && quantity !== null && unit) {
    const scaled = Math.round(quantity * scale * 10) / 10;
    if (unit === "克" || unit === "g") {
      if (scaled >= 500) return `约 ${(scaled / 500).toFixed(1).replace(/\.0$/, "")} 斤`;
      if (scaled >= 50) return `约 ${(scaled / 50).toFixed(1).replace(/\.0$/, "")} 两`;
      if (scaled >= 5) return `约 ${Math.max(1, Math.round(scaled / 5))} 茶匙`;
      return null;
    }
    if (unit === "毫升" || unit === "ml") {
      const spoons = Math.round((scaled / 15) * 10) / 10;
      const caps = Math.max(1, Math.round(scaled / 7));
      if (scaled >= 15) return `约 ${spoons} 瓷勺（约 ${caps} 个矿泉水瓶盖）`;
      return `约 ${caps} 个500ml矿泉水瓶盖`;
    }
    return null;
  }
  return rawNote;
}

function getOrCreateVoterClientId(): string {
  if (typeof window === "undefined") return "";
  const key = "xmetai-food-v2-voter";
  let token = localStorage.getItem(key);
  if (!token) {
    token =
      window.crypto?.randomUUID?.() ||
      `voter-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    localStorage.setItem(key, token);
  }
  return token;
}

export function RecipeDetailClient({ recipe }: { recipe: RecipeDetail }) {
  const [servings, setServings] = useState(recipe.servings || 2);
  const [favorited, setFavorited] = useState(recipe.is_favorited);
  const [checkedItems, setCheckedItems] = useState<Record<string, boolean>>({});
  const [toast, setToast] = useState("");
  const [likesCount, setLikesCount] = useState(0);
  const [dislikesCount, setDislikesCount] = useState(0);
  const [userVote, setUserVote] = useState<"up" | "down" | "none">("none");
  const [voting, setVoting] = useState(false);
  const [donateOpen, setDonateOpen] = useState(false);

  useEffect(() => {
    const clientId = getOrCreateVoterClientId();
    const qs = clientId ? `?client_id=${encodeURIComponent(clientId)}` : "";
    apiFetch<{
      likes_count: number;
      dislikes_count: number;
      user_vote: "up" | "down" | "none";
    }>(`/recipes/${recipe.id}/votes${qs}`)
      .then((res) => {
        setLikesCount(res.likes_count);
        setDislikesCount(res.dislikes_count);
        setUserVote(res.user_vote);
      })
      .catch(() => {});
  }, [recipe.id]);

  async function handleVote(target: "up" | "down") {
    if (voting) return;
    const nextVote: "up" | "down" | "none" = userVote === target ? "none" : target;
    setVoting(true);
    try {
      const clientId = getOrCreateVoterClientId();
      const res = await apiFetch<{
        likes_count: number;
        dislikes_count: number;
        user_vote: "up" | "down" | "none";
      }>(`/recipes/${recipe.id}/vote`, {
        method: "POST",
        body: JSON.stringify({ vote: nextVote, client_id: clientId }),
      });
      setLikesCount(res.likes_count);
      setDislikesCount(res.dislikes_count);
      setUserVote(res.user_vote);
    } catch {
      // ignore transient network errors
    } finally {
      setVoting(false);
    }
  }

  const scale = servings / Math.max(1, recipe.servings || 2);

  function formatAmount(quantity: number | null, unit: string | null, raw: string): string {
    if (quantity === null) return raw || "";
    const scaled = Math.round(quantity * scale * 10) / 10;
    return `${scaled}${unit || ""}`;
  }

  function toggleChecked(key: string) {
    setCheckedItems((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  async function handleToggleFavorite() {
    try {
      const res = await apiFetch<{ favorited: boolean }>("/me/favorites/toggle", {
        method: "POST",
        body: JSON.stringify({ recipe_id: recipe.id }),
      });
      setFavorited(res.favorited);
      setToast(res.favorited ? "已加入我的收藏" : "已取消收藏");
    } catch (err) {
      setToast(err instanceof Error ? err.message : "请先登录后再收藏");
    }
  }

  async function handleAddShoppingList() {
    try {
      const lists = await apiFetch<{ id: string }[]>("/me/shopping-lists");
      let listId = lists[0]?.id;
      if (!listId) {
        const created = await apiFetch<{ id: string }>("/me/shopping-lists", {
          method: "POST",
          body: JSON.stringify({ title: "我的买菜清单" }),
        });
        listId = created.id;
      }
      await apiFetch(`/me/shopping-lists/${listId}/from-recipe`, {
        method: "POST",
        body: JSON.stringify({ recipe_id: recipe.id, servings_scale: scale }),
      });
      setToast("已按当前人数加入买菜清单");
    } catch (err) {
      setToast(err instanceof Error ? err.message : "请先登录后使用购物清单");
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link href="/" className="text-sm font-medium text-forest hover:underline">
          ← 返回全部菜谱
        </Link>
        <div className="flex items-center gap-2">
          <button type="button" onClick={handleAddShoppingList} className="btn-primary">
            加入买菜清单
          </button>
        </div>
      </div>

      {toast && (
        <div className="rounded-xl bg-forest-mist px-4 py-2.5 text-sm text-forest">
          {toast}
        </div>
      )}

      {/* Magazine Hero Header */}
      <section className="paper-card overflow-hidden">
        <div className="grid lg:grid-cols-12">
          <div className="relative aspect-[16/10] bg-paper-warm lg:col-span-6 lg:aspect-auto lg:min-h-[340px]">
            {recipe.cover_url ? (
              <img
                src={recipe.cover_url}
                alt={recipe.name}
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-br from-[#dce8e0] via-[#eef3ec] to-[#f7f0e3] p-8">
                <span className="text-7xl">{recipe.icon}</span>
                <span className="mt-3 text-xs tracking-[0.2em] text-ink-muted">
                  {recipe.cuisine} · 精选教程
                </span>
              </div>
            )}
          </div>

          <div className="flex flex-col justify-between p-6 sm:p-8 lg:col-span-6">
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded-full bg-forest px-3 py-0.5 font-medium text-paper">
                  {recipe.cuisine}
                </span>
                {recipe.review_score > 0 && (
                  <span className="rounded-full bg-forest-mist px-2.5 py-0.5 font-semibold text-forest">
                    DeepSeek 质检 {recipe.review_score} 分
                  </span>
                )}
                {recipe.location && recipe.location.precision !== "pending" && (
                  <span className="rounded-full bg-paper-warm px-3 py-0.5 text-ink-muted">
                    📍 {recipe.location.province} · {recipe.location.city}
                  </span>
                )}
                <span className="rounded-full border border-[#dfd6c5] bg-paper px-3 py-0.5 text-ink-muted">
                  来源：{formatSourceLabel(recipe.source_code, recipe.reference_url)}
                </span>
              </div>

              <h1 className="font-serif text-3xl font-bold text-ink sm:text-4xl">
                {recipe.name}
                {recipe.variant_name && recipe.variant_name !== "经典" && (
                  <span className="ml-2 text-lg font-normal text-ink-muted">
                    · {recipe.variant_name}
                  </span>
                )}
              </h1>
              <p className="text-sm leading-relaxed text-ink-muted">{recipe.summary}</p>

              <div className="grid grid-cols-3 gap-3 rounded-2xl border border-[#e7dfd0] bg-paper p-3.5 text-center">
                <div>
                  <span className="block text-[11px] text-ink-muted">总耗时</span>
                  <strong className="mt-0.5 block font-serif text-base text-forest">
                    {recipe.time_minutes} 分钟
                  </strong>
                </div>
                <div className="border-x border-[#e7dfd0]">
                  <span className="block text-[11px] text-ink-muted">难度</span>
                  <strong className="mt-0.5 block font-serif text-base text-forest">
                    {recipe.difficulty}
                  </strong>
                </div>
                <div>
                  <span className="block text-[11px] text-ink-muted">标准份量</span>
                  <strong className="mt-0.5 block font-serif text-base text-forest">
                    {servings} 人份
                  </strong>
                </div>
              </div>

              {/* Bilibili-inspired Centered Reaction Bar in Lower-Middle */}
              <div className="mx-auto grid w-full max-w-[280px] grid-cols-3 items-start justify-items-center pt-6 pb-1">
                <button
                  type="button"
                  disabled={voting}
                  aria-label="赞"
                  aria-pressed={userVote === "up"}
                  onClick={() => handleVote("up")}
                  className={`group flex flex-col items-center gap-1 transition-all duration-200 active:scale-90 ${
                    userVote === "up"
                      ? "text-[#fb7299]"
                      : "text-[#61666d] hover:text-[#fb7299]"
                  }`}
                >
                  <span
                    className={`flex h-12 w-12 items-center justify-center rounded-full transition-all duration-200 ${
                      userVote === "up"
                        ? "bg-[#fb7299]/14 ring-2 ring-[#fb7299]/35"
                        : "bg-paper-warm/90 group-hover:bg-[#fb7299]/10"
                    }`}
                  >
                    <ThumbsUp
                      className={`h-6 w-6 transition-transform duration-200 group-hover:scale-110 ${
                        userVote === "up" ? "fill-current" : ""
                      }`}
                    />
                  </span>
                  <span className="h-4 text-xs font-semibold tabular-nums">
                    {likesCount > 0 ? likesCount : ""}
                  </span>
                </button>

                <button
                  type="button"
                  aria-label="收藏"
                  aria-pressed={favorited}
                  onClick={handleToggleFavorite}
                  className={`group flex flex-col items-center gap-1 transition-all duration-200 active:scale-90 ${
                    favorited
                      ? "text-[#f5a623]"
                      : "text-[#61666d] hover:text-[#f5a623]"
                  }`}
                >
                  <span
                    className={`flex h-12 w-12 items-center justify-center rounded-full transition-all duration-200 ${
                      favorited
                        ? "bg-[#f5a623]/15 ring-2 ring-[#f5a623]/35"
                        : "bg-paper-warm/90 group-hover:bg-[#f5a623]/10"
                    }`}
                  >
                    <Star
                      className={`h-6 w-6 transition-transform duration-200 group-hover:scale-110 ${
                        favorited ? "fill-current" : ""
                      }`}
                    />
                  </span>
                  <span className="h-4 text-xs font-semibold tabular-nums" />
                </button>

                <button
                  type="button"
                  disabled={voting}
                  aria-label="踩"
                  aria-pressed={userVote === "down"}
                  onClick={() => handleVote("down")}
                  className={`group flex flex-col items-center gap-1 transition-all duration-200 active:scale-90 ${
                    userVote === "down"
                      ? "text-ink"
                      : "text-[#61666d] hover:text-ink"
                  }`}
                >
                  <span
                    className={`flex h-12 w-12 items-center justify-center rounded-full transition-all duration-200 ${
                      userVote === "down"
                        ? "bg-ink/12 ring-2 ring-ink/25"
                        : "bg-paper-warm/90 group-hover:bg-ink/8"
                    }`}
                  >
                    <ThumbsDown
                      className={`h-6 w-6 transition-transform duration-200 group-hover:scale-110 ${
                        userVote === "down" ? "fill-current" : ""
                      }`}
                    />
                  </span>
                  <span className="h-4 text-xs font-semibold tabular-nums">
                    {dislikesCount > 0 ? dislikesCount : ""}
                  </span>
                </button>
              </div>
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[#ece4d5] pt-4">
              <div className="flex items-center gap-2 text-sm">
                <span className="text-xs text-ink-muted">按人数换算用量：</span>
                <button
                  type="button"
                  onClick={() => setServings((s) => Math.max(1, s - 1))}
                  className="h-7 w-7 rounded-full border border-[#d6ccb8] bg-paper hover:border-forest"
                >
                  -
                </button>
                <strong className="w-10 text-center font-serif">{servings} 人</strong>
                <button
                  type="button"
                  onClick={() => setServings((s) => Math.min(12, s + 1))}
                  className="h-7 w-7 rounded-full border border-[#d6ccb8] bg-paper hover:border-forest"
                >
                  +
                </button>
              </div>

              {recipe.variants.length > 1 && (
                <div className="flex flex-wrap gap-1.5">
                  {recipe.variants.map((v) => (
                    <Link
                      key={v.id}
                      href={`/recipes/${v.slug}`}
                      className={`rounded-full px-3 py-1 text-xs transition ${
                        v.slug === recipe.slug
                          ? "bg-forest text-paper font-medium"
                          : "bg-paper-warm text-ink hover:bg-forest-mist"
                      }`}
                    >
                      {v.variant_name}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Main Content: Sticky Prep Checklist + Step-by-Step Guide */}
      <div className="grid gap-8 lg:grid-cols-12">
        <aside className="space-y-6 lg:col-span-4">
          <div className="paper-card p-5 lg:sticky lg:top-24">
            <div className="flex items-center justify-between">
              <h2 className="font-serif text-lg font-bold text-ink">备料清单</h2>
              <span className="text-[11px] text-ink-muted">点击勾选已备好</span>
            </div>

            <div className="mt-4">
              <p className="text-xs font-semibold tracking-wider text-forest">主食材</p>
              <ul className="mt-2 divide-y divide-[#efe8da] text-sm">
                {recipe.ingredients.map((item, idx) => {
                  const key = `m-${idx}`;
                  const done = Boolean(checkedItems[key]);
                  return (
                    <li key={key}>
                      <button
                        type="button"
                        onClick={() => toggleChecked(key)}
                        className={`flex w-full items-center justify-between py-2.5 text-left transition ${
                          done ? "text-ink-muted line-through opacity-60" : "text-ink"
                        }`}
                      >
                        <span className="flex items-center gap-2">
                          <span
                            className={`flex h-4 w-4 items-center justify-center rounded border text-[10px] ${
                              done
                                ? "border-forest bg-forest text-paper"
                                : "border-[#cbbda6] bg-paper"
                            }`}
                          >
                            {done ? "✓" : ""}
                          </span>
                          {item.name}
                        </span>
                        <span className="text-right">
                          <span className="block font-medium text-forest">
                            {formatAmount(item.quantity, item.unit, item.amount)}
                          </span>
                          {formatDynamicRef(item.quantity, item.unit, scale, item.note) && (
                            <span className="block text-[11px] text-ink-muted">
                              {formatDynamicRef(item.quantity, item.unit, scale, item.note)}
                            </span>
                          )}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>

            {recipe.seasonings.length > 0 && (
              <div className="mt-5 border-t border-[#e8e0d0] pt-4">
                <p className="text-xs font-semibold tracking-wider text-forest">调味料</p>
                <ul className="mt-2 divide-y divide-[#efe8da] text-sm">
                  {recipe.seasonings.map((item, idx) => {
                    const key = `s-${idx}`;
                    const done = Boolean(checkedItems[key]);
                    return (
                      <li key={key}>
                        <button
                          type="button"
                          onClick={() => toggleChecked(key)}
                          className={`flex w-full items-center justify-between py-2 text-left transition ${
                            done ? "text-ink-muted line-through opacity-60" : "text-ink"
                          }`}
                        >
                          <span className="flex items-center gap-2">
                            <span
                              className={`flex h-4 w-4 items-center justify-center rounded border text-[10px] ${
                                done
                                  ? "border-forest bg-forest text-paper"
                                  : "border-[#cbbda6] bg-paper"
                              }`}
                            >
                              {done ? "✓" : ""}
                            </span>
                            {item.name}
                          </span>
                          <span className="text-right">
                            <span className="block font-medium text-ink">
                              {formatAmount(item.quantity, item.unit, item.amount)}
                            </span>
                            {formatDynamicRef(item.quantity, item.unit, scale, item.note) && (
                              <span className="block text-[11px] text-ink-muted">
                                {formatDynamicRef(item.quantity, item.unit, scale, item.note)}
                              </span>
                            )}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </div>
        </aside>

        <div className="space-y-6 lg:col-span-8">
          <div className="flex items-center justify-between">
            <h2 className="font-serif text-2xl font-bold text-ink">保姆级分步教程</h2>
            <span className="text-xs text-ink-muted">共 {recipe.steps.length} 步</span>
          </div>

          <ol className="space-y-5">
            {recipe.steps.map((step) => {
              const { main, criterion } = splitCriterion(step.instruction);
              const heat = step.heat_level ? HEAT_BADGE[step.heat_level] : null;
              const durText = formatDuration(step.duration_seconds);

              return (
                <li key={step.position} className="paper-card overflow-hidden p-5 sm:p-6">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#efe8da] pb-3">
                    <div className="flex items-center gap-2.5">
                      <span className="flex h-8 w-8 items-center justify-center rounded-full bg-forest font-serif text-sm font-bold text-paper">
                        {step.position}
                      </span>
                      <span className="text-sm font-semibold text-ink">第 {step.position} 步</span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {heat && (
                        <span className={`rounded-full border px-2.5 py-0.5 font-medium ${heat.style}`}>
                          {heat.label}
                        </span>
                      )}
                      {durText && (
                        <span className="rounded-full bg-paper-warm px-2.5 py-0.5 text-ink-muted">
                          ⏱ {durText}
                        </span>
                      )}
                    </div>
                  </div>

                  <p className="mt-4 text-[15px] leading-7 text-ink">{main}</p>

                  {step.media_url && (
                    <div className="mt-4 overflow-hidden rounded-xl border border-[#e6decb] bg-paper-warm">
                      <img
                        src={step.media_url}
                        alt={`${recipe.name} 第 ${step.position} 步`}
                        loading="lazy"
                        className="aspect-[16/10] w-full object-cover"
                      />
                    </div>
                  )}

                  {criterion && (
                    <div className="mt-4 rounded-xl border border-forest/20 bg-forest-mist/50 px-4 py-3 text-xs leading-relaxed text-forest">
                      <strong className="mr-1.5">👁 完成判据：</strong>
                      {criterion}
                    </div>
                  )}

                  {step.safety_note && (
                    <div className="mt-3 rounded-xl border border-terracotta/25 bg-terracotta-soft/60 px-4 py-2.5 text-xs leading-relaxed text-terracotta">
                      <strong className="mr-1.5">⚠ 注意事项：</strong>
                      {step.safety_note}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>

          {recipe.tips.length > 0 && (
            <div className="paper-card border-forest/25 bg-forest-mist/35 p-6">
              <h3 className="font-serif text-lg font-bold text-forest">防翻车指南与火候贴士</h3>
              <ul className="mt-3 space-y-2 text-sm leading-relaxed text-ink">
                {recipe.tips.map((tip, idx) => (
                  <li key={idx} className="flex gap-2">
                    <span className="text-forest">•</span>
                    <span>{tip}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Warm Appreciation Card below steps */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#e8dfd0] bg-gradient-to-r from-[#fbf7ef] to-[#f7efe3] px-5 py-4">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/85 text-terracotta shadow-sm">
                <Coffee className="h-5 w-5" />
              </span>
              <div>
                <p className="font-serif text-sm font-bold text-ink">
                  这道菜帮你省心做成功了吗？
                </p>
                <p className="mt-0.5 text-xs text-ink-muted">
                  灶见无广告免费开放，随心请作者喝杯咖啡，支持服务器与 AI 质检。
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDonateOpen(true)}
              className="shrink-0 rounded-full bg-terracotta px-4 py-2 text-xs font-medium text-paper shadow-sm transition hover:bg-terracotta/90"
            >
              请喝咖啡 ☕
            </button>
          </div>

          {/* Source Attribution Card */}
          <div className="rounded-2xl border border-[#e5dccb] bg-paper/80 px-5 py-4 text-xs text-ink-muted">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <strong className="text-ink">内容来源：</strong>
                <span>{formatSourceLabel(recipe.source_code, recipe.reference_url)}</span>
              </div>
              {recipe.reference_url && (
                <a
                  href={recipe.reference_url}
                  target="_blank"
                  rel="noopener noreferrer nofollow"
                  className="font-medium text-forest hover:underline"
                >
                  查看原始出处 ↗
                </a>
              )}
            </div>
            <p className="mt-1.5 leading-relaxed opacity-85">
              原始菜谱与实拍图片归原作者及来源站点所有；步骤经「灶见」结构化整理与 DeepSeek 火候/安全质检，仅供家庭烹饪参考。
            </p>
          </div>
        </div>
      </div>

      <DonateModal open={donateOpen} onClose={() => setDonateOpen(false)} />
    </div>
  );
}
