"use client";

import Link from "next/link";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import type { RecipeDetail } from "@/lib/types";

export function RecipeDetailClient({ recipe }: { recipe: RecipeDetail }) {
  const [servings, setServings] = useState(recipe.servings || 2);
  const [favorited, setFavorited] = useState(recipe.is_favorited);
  const [toast, setToast] = useState("");

  const scale = servings / Math.max(1, recipe.servings || 2);

  function formatAmount(quantity: number | null, unit: string | null, raw: string): string {
    if (quantity === null) return raw;
    const scaled = Math.round(quantity * scale * 10) / 10;
    return `${scaled}${unit || ""}`;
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
        <Link href="/recipes" className="text-sm text-forest hover:underline">
          ← 返回全部菜谱
        </Link>
        <div className="flex items-center gap-2">
          <button type="button" onClick={handleToggleFavorite} className="btn-quiet">
            {favorited ? "★ 已收藏" : "☆ 收藏菜谱"}
          </button>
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

      <section className="paper-card p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-forest-mist px-3 py-0.5 font-medium text-forest">
                {recipe.cuisine}
              </span>
              {recipe.location && recipe.location.precision !== "pending" && (
                <span className="rounded-full bg-paper-warm px-3 py-0.5 text-ink-muted">
                  📍 {recipe.location.province} · {recipe.location.city}
                </span>
              )}
              <span className="text-ink-muted">⏱ {recipe.time_minutes} 分钟</span>
              <span className="text-ink-muted">难度：{recipe.difficulty}</span>
            </div>
            <h1 className="font-serif text-3xl font-bold text-ink">
              {recipe.icon} {recipe.name}
            </h1>
            <p className="max-w-2xl text-sm leading-relaxed text-ink-muted">{recipe.summary}</p>
          </div>

          <div className="flex items-center gap-2 rounded-xl border border-[#e3dac8] bg-paper px-3 py-2 text-sm">
            <span className="text-xs text-ink-muted">按人数换算：</span>
            <button
              type="button"
              onClick={() => setServings((s) => Math.max(1, s - 1))}
              className="h-7 w-7 rounded-full border border-[#d6ccb8] hover:border-forest"
            >
              -
            </button>
            <strong className="w-10 text-center font-serif">{servings} 人</strong>
            <button
              type="button"
              onClick={() => setServings((s) => Math.min(12, s + 1))}
              className="h-7 w-7 rounded-full border border-[#d6ccb8] hover:border-forest"
            >
              +
            </button>
          </div>
        </div>

        {recipe.variants.length > 1 && (
          <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-[#ece4d5] pt-4">
            <span className="text-xs text-ink-muted">已审核做法版本：</span>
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
                {v.variant_name}（{v.time_minutes} 分钟）
              </Link>
            ))}
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-12">
        <aside className="space-y-6 lg:col-span-4">
          <div className="paper-card p-5">
            <h2 className="font-serif text-lg font-bold text-ink">主食材</h2>
            <ul className="mt-3 divide-y divide-[#efe8da] text-sm">
              {recipe.ingredients.map((item, idx) => (
                <li key={idx} className="flex items-center justify-between py-2">
                  <span>{item.name}</span>
                  <span className="font-medium text-forest">
                    {formatAmount(item.quantity, item.unit, item.amount)}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="paper-card p-5">
            <h2 className="font-serif text-lg font-bold text-ink">调味料</h2>
            <ul className="mt-3 divide-y divide-[#efe8da] text-sm">
              {recipe.seasonings.map((item, idx) => (
                <li key={idx} className="flex items-center justify-between py-2">
                  <span>{item.name}</span>
                  <span className="text-ink-muted">
                    {formatAmount(item.quantity, item.unit, item.amount)}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </aside>

        <div className="space-y-6 lg:col-span-8">
          <div className="paper-card p-6">
            <h2 className="font-serif text-xl font-bold text-ink">详细步骤</h2>
            <ol className="mt-4 space-y-4">
              {recipe.steps.map((step) => (
                <li key={step.position} className="flex gap-4">
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-forest text-xs font-bold text-paper">
                    {step.position}
                  </span>
                  <div className="space-y-1">
                    <p className="text-sm leading-relaxed text-ink">{step.instruction}</p>
                    {step.safety_note && (
                      <p className="text-xs text-terracotta">⚠ {step.safety_note}</p>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </div>

          {recipe.tips.length > 0 && (
            <div className="paper-card border-forest/25 bg-forest-mist/40 p-6">
              <h2 className="font-serif text-lg font-bold text-forest">火候与小贴士</h2>
              <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-ink">
                {recipe.tips.map((tip, idx) => (
                  <li key={idx}>{tip}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
