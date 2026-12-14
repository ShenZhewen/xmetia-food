import Link from "next/link";
import { apiFetch } from "@/lib/api";
import type { StatsOverview } from "@/lib/types";

export const dynamic = "force-dynamic";

async function loadStats(): Promise<StatsOverview | null> {
  try {
    return await apiFetch<StatsOverview>("/stats", { cache: "no-store" });
  } catch {
    return null;
  }
}

const ENTRY_CARDS = [
  {
    num: "01",
    label: "CURATED RECIPES",
    title: "全部菜谱",
    desc: "按菜名、食材、耗时、菜系与标签精准检索。每道菜支持多流派做法切换与人数用量换算。",
    href: "/recipes",
    cta: "进入菜谱库",
    icons: "🍅 🥦 🍜 🥩",
  },
  {
    num: "02",
    label: "FLAVOR ATLAS",
    title: "风味地图",
    desc: "按城市、省域、全国流传标注地域精度，点击中国风味坐标探索地道地方菜。",
    href: "/map",
    cta: "打开风味地图",
    icons: "🗺️ 🌶️ 🥟 🍲",
  },
  {
    num: "03",
    label: "DEEPSEEK STUDIO",
    title: "AI 烹饪助手",
    desc: "把冰箱里的食材、人数与时间告诉 AI，流式实时查库并生成可落地的做菜方案。",
    href: "/assistant",
    cta: "开始对话",
    icons: "✦ 🍳 🧄 🔥",
  },
  {
    num: "04",
    label: "COOKING PRACTICE",
    title: "做菜小游戏",
    desc: "备菜、火候、调味、出餐四阶段互动闯关，合成音效 + 错题解释 + 云端排行榜。",
    href: "/game",
    cta: "开始闯关",
    icons: "🎮 🔪 🧂 ⭐",
  },
];

export default async function HomePage() {
  const stats = await loadStats();

  return (
    <div className="space-y-14">
      <section className="grid gap-8 lg:grid-cols-12 lg:items-center">
        <div className="space-y-6 lg:col-span-7">
          <div className="inline-flex items-center gap-3 text-xs font-medium tracking-[0.18em] text-forest">
            <span>今日灵感</span>
            <span className="h-px w-8 bg-forest/30" />
            <span>从一顿好饭开始</span>
          </div>
          <h1 className="font-serif text-4xl font-bold leading-tight text-ink sm:text-5xl">
            想吃什么，
            <span className="text-forest">聊着做。</span>
          </h1>
          <p className="max-w-xl text-base leading-relaxed text-ink-muted">
            先看看经过严格结构化整理的经典菜谱，或者把冰箱里现有的食材告诉 AI。
            两种方式，都落到一份真正能照着做的教程与购物清单。
          </p>
          <div className="flex flex-wrap gap-3">
            <Link href="/recipes" className="btn-primary">
              浏览全部菜谱 ↗
            </Link>
            <Link href="/assistant" className="btn-quiet">
              和 AI 聊聊 ✦
            </Link>
          </div>
        </div>

        <div className="paper-card p-6 lg:col-span-5">
          <div className="flex items-center justify-between text-xs text-ink-muted">
            <span className="font-medium tracking-wider">今日菜谱库</span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-forest-mist px-2.5 py-0.5 font-medium text-forest">
              <span className="h-1.5 w-1.5 rounded-full bg-forest" />
              LIVE
            </span>
          </div>
          <div className="my-6 flex justify-center">
            <div className="flex h-24 w-24 items-center justify-center rounded-full bg-paper-warm text-5xl shadow-inner">
              🥢
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3 border-y border-[#e7dfd0] py-4 text-center">
            <div>
              <strong className="block font-serif text-2xl text-forest">
                {stats?.recipe_count ?? "—"}
              </strong>
              <span className="text-xs text-ink-muted">道精选做法</span>
            </div>
            <div>
              <strong className="block font-serif text-2xl text-forest">
                {stats?.cuisine_count ?? "—"}
              </strong>
              <span className="text-xs text-ink-muted">种菜系风味</span>
            </div>
            <div>
              <strong className="block font-serif text-2xl text-forest">
                {stats?.ingredient_count ?? "—"}
              </strong>
              <span className="text-xs text-ink-muted">种标准食材</span>
            </div>
          </div>
          <p className="mt-4 text-center text-xs text-ink-muted">
            PostgreSQL 唯一事实源 · 地域风味考据 · DeepSeek 流式工具调用
          </p>
        </div>
      </section>

      <section className="space-y-6">
        <div>
          <p className="text-xs font-medium tracking-[0.18em] text-forest">从这里开始</p>
          <h2 className="mt-1 font-serif text-2xl font-bold text-ink">今天，想怎么找菜？</h2>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          {ENTRY_CARDS.map((card) => (
            <Link
              key={card.href}
              href={card.href}
              className="paper-card group flex flex-col justify-between p-6 hover:-translate-y-0.5 hover:border-forest/50 hover:shadow-soft"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-ink-muted">{card.num}</span>
                  <span className="text-xl">{card.icons}</span>
                </div>
                <p className="mt-4 text-[11px] font-semibold tracking-[0.16em] text-forest">
                  {card.label}
                </p>
                <h3 className="mt-1 font-serif text-xl font-bold text-ink group-hover:text-forest">
                  {card.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-muted">{card.desc}</p>
              </div>
              <span className="mt-5 inline-flex items-center gap-1 text-sm font-medium text-forest">
                {card.cta} <span aria-hidden="true">↗</span>
              </span>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
