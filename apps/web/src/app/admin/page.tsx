"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

interface AdminRecipeRow {
  id: string;
  slug: string;
  name: string;
  cuisine: string;
  variant_name: string;
  status: string;
  published_rank: number | null;
  review_score: number;
  has_cover: boolean;
  source_code: string | null;
}

interface AdminRecipeDetail {
  id: string;
  slug: string;
  name: string;
  summary: string;
  cuisine: string;
  difficulty: string;
  time_minutes: number;
  servings: number;
  variant_name: string;
  status: string;
  published_rank: number | null;
  review_score: number;
  source_code: string | null;
  reference_url: string | null;
  cover_url: string | null;
  tags: string[];
  tips: string[];
  location: { province: string; city: string; precision: string; note: string } | null;
  ingredients: { name: string; amount: string; note: string | null; section: string }[];
  steps: {
    position: number;
    instruction: string;
    duration_seconds: number | null;
    heat_level: string | null;
    safety_note: string | null;
    media_url: string | null;
  }[];
  reviews: {
    id: number;
    reviewer_type: string;
    reviewer_name: string;
    verdict: string;
    rationale: string;
    created_at: string;
  }[];
}

interface AdminJob {
  id: string;
  job_type: string;
  target: string;
  status: string;
  created_at: string;
}

const STATUS_TABS = [
  { key: "", label: "全部" },
  { key: "reviewed", label: "待人工审核" },
  { key: "published", label: "已发布" },
  { key: "archived", label: "已归档" },
];

export default function AdminPage() {
  const [recipes, setRecipes] = useState<AdminRecipeRow[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState("reviewed");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);

  const [jobs, setJobs] = useState<AdminJob[]>([]);
  const [target, setTarget] = useState("888道家常菜配方大全");
  const [jobType, setJobType] = useState("local_import");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Review Drawer State
  const [inspecting, setInspecting] = useState<AdminRecipeDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [reviewRank, setReviewRank] = useState(1);
  const [reviewScore, setReviewScore] = useState(90);
  const [rationale, setRationale] = useState("");
  const [busyAction, setBusyAction] = useState(false);

  async function loadRecipes(nextPage = page, nextStatus = statusFilter, nextSearch = search) {
    setError("");
    try {
      const params = new URLSearchParams({
        page: String(nextPage),
        page_size: "25",
      });
      if (nextStatus) params.set("status", nextStatus);
      if (nextSearch.trim()) params.set("q", nextSearch.trim());
      const res = await apiFetch<{
        items: AdminRecipeRow[];
        total: number;
        has_more: boolean;
        counts: Record<string, number>;
      }>(`/admin/recipes?${params.toString()}`);
      setRecipes(res.items || []);
      setTotal(res.total || 0);
      setHasMore(Boolean(res.has_more));
      setCounts(res.counts || {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "需要编辑或管理员权限才能访问此页面");
    }
  }

  async function loadJobs() {
    try {
      const jobRes = await apiFetch<{ items: AdminJob[] }>("/admin/ingestion/jobs?limit=15");
      setJobs(jobRes.items || []);
    } catch {
      // ignore if not logged in
    }
  }

  useEffect(() => {
    loadRecipes(page, statusFilter, search);
    loadJobs();
  }, [page, statusFilter]);

  async function openInspector(recipeId: string) {
    setLoadingDetail(true);
    setError("");
    try {
      const detail = await apiFetch<AdminRecipeDetail>(`/admin/recipes/${recipeId}`);
      setInspecting(detail);
      setReviewRank(detail.published_rank || 1);
      setReviewScore(detail.review_score > 0 ? Math.round(detail.review_score) : 90);
      setRationale("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载菜谱详情失败");
    } finally {
      setLoadingDetail(false);
    }
  }

  async function submitManualReview(
    recipeId: string,
    verdict: "approve" | "needs_revision" | "reject",
    publish: boolean,
  ) {
    setBusyAction(true);
    setError("");
    try {
      await apiFetch(`/admin/recipes/${recipeId}/review`, {
        method: "POST",
        body: JSON.stringify({
          verdict,
          review_score: reviewScore,
          published_rank: publish ? reviewRank : null,
          rationale: rationale.trim() || (publish ? "人工复核通过并上架" : "人工审核处理"),
          publish,
        }),
      });
      setNotice(
        publish
          ? `已人工审核通过并上架（排名 #${reviewRank}）`
          : verdict === "reject"
            ? "已归档拒绝该菜谱"
            : "已标记为待修改",
      );
      setInspecting(null);
      await loadRecipes();
    } catch (err) {
      setError(err instanceof Error ? err.message : "审核操作失败");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleAiQa(recipeId: string) {
    setBusyAction(true);
    setError("");
    setNotice("正在调用 DeepSeek 执行保姆级防幻觉质检，请稍候…");
    try {
      const res = await apiFetch<{
        passed: boolean;
        review_score?: number;
        rationale?: string;
        issues?: string[];
      }>(`/admin/recipes/${recipeId}/ai-qa`, { method: "POST" });
      if (res.passed) {
        setNotice(`DeepSeek 质检通过（${res.review_score} 分）：${res.rationale || ""}`);
      } else {
        setError(`防幻觉校验未通过：${(res.issues || []).join("；")}`);
      }
      await loadRecipes();
      if (inspecting?.id === recipeId) {
        await openInspector(recipeId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI 质检失败");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleCreateJob(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch("/admin/ingestion/jobs", {
        method: "POST",
        body: JSON.stringify({ job_type: jobType, target }),
      });
      setNotice("已提交异步导入/采集任务");
      await loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "任务创建失败");
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-[0.18em] text-terracotta">ADMIN WORKBENCH</p>
          <h1 className="mt-1 font-serif text-3xl font-bold text-ink">内容审核与导入工作台</h1>
        </div>
        <div className="flex flex-wrap gap-3 text-xs">
          <span className="rounded-full bg-forest-mist px-3 py-1 font-medium text-forest">
            已发布：{counts.published ?? 0}
          </span>
          <span className="rounded-full bg-amber-100 px-3 py-1 font-medium text-amber-900">
            待人工审核：{counts.reviewed ?? 0}
          </span>
          <span className="rounded-full bg-paper-warm px-3 py-1 text-ink-muted">
            已归档：{counts.archived ?? 0}
          </span>
        </div>
      </div>

      {error && (
        <div className="rounded-xl bg-terracotta-soft p-4 text-sm text-terracotta">{error}</div>
      )}
      {notice && (
        <div className="rounded-xl bg-forest-mist p-4 text-sm text-forest">{notice}</div>
      )}

      {/* Recipe Review Queue */}
      <section className="paper-card space-y-4 p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {STATUS_TABS.map((tab) => (
              <button
                key={tab.key || "all"}
                type="button"
                onClick={() => {
                  setStatusFilter(tab.key);
                  setPage(1);
                }}
                className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                  statusFilter === tab.key
                    ? "bg-forest text-paper"
                    : "bg-paper-warm text-ink-muted hover:text-ink"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              setPage(1);
              loadRecipes(1, statusFilter, search);
            }}
            className="flex gap-2"
          >
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索菜名 / 菜系"
              className="rounded-full border border-[#d8cebc] bg-paper px-4 py-1.5 text-xs outline-none focus:border-forest"
            />
            <button type="submit" className="btn-quiet py-1.5 text-xs">
              搜索
            </button>
          </form>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#e5dccb] text-xs text-ink-muted">
              <tr>
                <th className="py-2.5">菜名 / 变体</th>
                <th className="py-2.5">分类</th>
                <th className="py-2.5">状态 / 排名</th>
                <th className="py-2.5">评分 / 图</th>
                <th className="py-2.5">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#f0e9db]">
              {recipes.map((r) => (
                <tr key={r.id} className="hover:bg-paper/60">
                  <td className="py-3 font-medium">
                    <span className="text-ink">{r.name}</span>
                    <span className="ml-1.5 text-xs text-ink-muted">({r.variant_name})</span>
                  </td>
                  <td className="py-3 text-xs text-ink-muted">{r.cuisine}</td>
                  <td className="py-3 text-xs">
                    <span
                      className={`rounded-full px-2 py-0.5 ${
                        r.status === "published"
                          ? "bg-forest-mist text-forest"
                          : r.status === "reviewed"
                            ? "bg-amber-100 text-amber-900"
                            : "bg-paper-warm text-ink-muted"
                      }`}
                    >
                      {r.status}
                      {r.published_rank ? ` #${r.published_rank}` : ""}
                    </span>
                  </td>
                  <td className="py-3 text-xs">
                    <span>{r.review_score > 0 ? `${r.review_score} 分` : "未质检"}</span>
                    <span className="ml-2">{r.has_cover ? "🖼️" : "—"}</span>
                  </td>
                  <td className="py-3">
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => openInspector(r.id)}
                        className="rounded-full bg-forest px-3 py-1 text-xs font-medium text-paper hover:bg-forest-deep"
                      >
                        查看与人工审核
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => handleAiQa(r.id)}
                        className="rounded-full bg-paper-warm px-3 py-1 text-xs text-ink hover:bg-terracotta hover:text-white"
                      >
                        DeepSeek 质检
                      </button>
                      {r.status === "published" && (
                        <Link
                          href={`/recipes/${r.slug}`}
                          target="_blank"
                          className="rounded-full border border-[#d6ccb8] px-2.5 py-1 text-xs text-ink-muted hover:border-forest hover:text-forest"
                        >
                          前台预览 ↗
                        </Link>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-[#ebe3d3] pt-3 text-xs text-ink-muted">
          <span>
            共 {total} 条，第 {page} 页
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="btn-quiet py-1 text-xs"
            >
              上一页
            </button>
            <button
              type="button"
              disabled={!hasMore}
              onClick={() => setPage((p) => p + 1)}
              className="btn-quiet py-1 text-xs"
            >
              下一页
            </button>
          </div>
        </div>
      </section>

      {/* Ingestion Jobs */}
      <section className="paper-card p-6">
        <h2 className="font-serif text-lg font-bold text-ink">触发采集 / 本地资料解析任务</h2>
        <form onSubmit={handleCreateJob} className="mt-4 flex flex-wrap gap-3">
          <select
            value={jobType}
            onChange={(e) => setJobType(e.target.value)}
            className="rounded-xl border border-[#d8cebc] bg-paper px-3 py-2 text-sm"
          >
            <option value="local_import">本地配方目录导入</option>
            <option value="recipe_crawl">网页菜谱采集</option>
            <option value="ai_review">AI 初审评分</option>
          </select>
          <input
            type="text"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            className="flex-1 rounded-xl border border-[#d8cebc] bg-paper px-3.5 py-2 text-sm"
            placeholder="目录路径或目标 URL"
          />
          <button type="submit" className="btn-primary">
            入队执行
          </button>
        </form>

        {jobs.length > 0 && (
          <ul className="mt-4 divide-y divide-[#efe8da] text-xs">
            {jobs.map((j) => (
              <li key={j.id} className="flex items-center justify-between py-2">
                <span>
                  <strong className="mr-2 text-forest">[{j.job_type}]</strong>
                  {j.target}
                </span>
                <span className="rounded-full bg-paper-warm px-2.5 py-0.5">{j.status}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Full Content Manual Review Drawer */}
      {(inspecting || loadingDetail) && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-ink/45 backdrop-blur-xs"
          onClick={() => !busyAction && setInspecting(null)}
        >
          <div
            className="flex h-full w-full max-w-3xl flex-col bg-paper shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[#e5dccb] px-6 py-4">
              <div>
                <p className="text-[11px] font-semibold tracking-widest text-terracotta">
                  人工内容审查
                </p>
                <h2 className="font-serif text-xl font-bold text-ink">
                  {loadingDetail ? "正在加载完整菜谱…" : inspecting?.name}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setInspecting(null)}
                className="rounded-full border border-[#d6ccb8] px-3 py-1 text-xs text-ink-muted hover:text-ink"
              >
                关闭 ✕
              </button>
            </div>

            {inspecting && (
              <>
                <div className="flex-1 space-y-6 overflow-y-auto p-6">
                  {inspecting.cover_url && (
                    <img
                      src={inspecting.cover_url}
                      alt={inspecting.name}
                      className="aspect-[16/9] w-full rounded-2xl object-cover"
                    />
                  )}

                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded-full bg-forest px-2.5 py-0.5 text-paper">
                      {inspecting.cuisine}
                    </span>
                    <span className="rounded-full bg-paper-warm px-2.5 py-0.5">
                      状态：{inspecting.status}
                    </span>
                    <span className="rounded-full bg-forest-mist px-2.5 py-0.5 text-forest">
                      当前评分：{inspecting.review_score}
                    </span>
                    {inspecting.location && (
                      <span className="rounded-full bg-paper-warm px-2.5 py-0.5">
                        📍 {inspecting.location.province} · {inspecting.location.city}
                      </span>
                    )}
                    {inspecting.reference_url && (
                      <a
                        href={inspecting.reference_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-forest hover:underline"
                      >
                        查看原始出处 ↗
                      </a>
                    )}
                  </div>

                  <p className="text-sm leading-relaxed text-ink-muted">{inspecting.summary}</p>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="rounded-xl border border-[#e5dccb] bg-paper-card p-4">
                      <h3 className="font-serif text-sm font-bold text-forest">主食材</h3>
                      <ul className="mt-2 space-y-1.5 text-xs">
                        {inspecting.ingredients
                          .filter((i) => i.section !== "seasoning")
                          .map((i, idx) => (
                            <li key={idx} className="flex justify-between gap-2">
                              <span>{i.name}</span>
                              <span className="text-right text-ink-muted">
                                {i.amount} {i.note ? `(${i.note})` : ""}
                              </span>
                            </li>
                          ))}
                      </ul>
                    </div>
                    <div className="rounded-xl border border-[#e5dccb] bg-paper-card p-4">
                      <h3 className="font-serif text-sm font-bold text-forest">调味料</h3>
                      <ul className="mt-2 space-y-1.5 text-xs">
                        {inspecting.ingredients
                          .filter((i) => i.section === "seasoning")
                          .map((i, idx) => (
                            <li key={idx} className="flex justify-between gap-2">
                              <span>{i.name}</span>
                              <span className="text-right text-ink-muted">
                                {i.amount} {i.note ? `(${i.note})` : ""}
                              </span>
                            </li>
                          ))}
                      </ul>
                    </div>
                  </div>

                  <div className="space-y-3">
                    <h3 className="font-serif text-base font-bold text-ink">
                      完整步骤（{inspecting.steps.length} 步）
                    </h3>
                    {inspecting.steps.map((s) => (
                      <div
                        key={s.position}
                        className="rounded-xl border border-[#e5dccb] bg-paper-card p-4 text-sm"
                      >
                        <div className="flex items-center justify-between text-xs text-ink-muted">
                          <strong className="text-forest">第 {s.position} 步</strong>
                          <span>
                            {s.heat_level ? `火候:${s.heat_level} ` : ""}
                            {s.duration_seconds ? `约${s.duration_seconds}秒` : ""}
                          </span>
                        </div>
                        <p className="mt-1.5 leading-relaxed text-ink">{s.instruction}</p>
                        {s.media_url && (
                          <img
                            src={s.media_url}
                            alt={`步骤 ${s.position}`}
                            className="mt-3 aspect-[16/10] w-full rounded-lg object-cover"
                          />
                        )}
                        {s.safety_note && (
                          <p className="mt-2 text-xs text-terracotta">⚠ {s.safety_note}</p>
                        )}
                      </div>
                    ))}
                  </div>

                  {inspecting.reviews.length > 0 && (
                    <div className="space-y-2">
                      <h3 className="font-serif text-sm font-bold text-ink">历史审核记录</h3>
                      {inspecting.reviews.map((rv) => (
                        <div
                          key={rv.id}
                          className="rounded-lg bg-paper-warm/70 px-3 py-2 text-xs text-ink-muted"
                        >
                          <strong className="text-ink">
                            [{rv.reviewer_type}] {rv.reviewer_name} → {rv.verdict}
                          </strong>
                          <p className="mt-0.5">{rv.rationale}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Sticky Manual Review Action Bar */}
                <div className="space-y-3 border-t border-[#e5dccb] bg-paper-card p-5">
                  <div className="grid gap-3 sm:grid-cols-3">
                    <label className="text-xs text-ink-muted">
                      发布排名（1–4）
                      <select
                        value={reviewRank}
                        onChange={(e) => setReviewRank(Number(e.target.value))}
                        className="mt-1 w-full rounded-lg border border-[#d8cebc] bg-paper px-2.5 py-1.5 text-sm text-ink"
                      >
                        <option value={1}>#1 首推做法</option>
                        <option value={2}>#2 备选流派</option>
                        <option value={3}>#3 备选流派</option>
                        <option value={4}>#4 备选流派</option>
                      </select>
                    </label>
                    <label className="text-xs text-ink-muted">
                      人工评分（0–100）
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={reviewScore}
                        onChange={(e) => setReviewScore(Number(e.target.value))}
                        className="mt-1 w-full rounded-lg border border-[#d8cebc] bg-paper px-2.5 py-1.5 text-sm text-ink"
                      />
                    </label>
                    <label className="text-xs text-ink-muted">
                      审核意见
                      <input
                        type="text"
                        value={rationale}
                        onChange={(e) => setRationale(e.target.value)}
                        placeholder="选填理由…"
                        className="mt-1 w-full rounded-lg border border-[#d8cebc] bg-paper px-2.5 py-1.5 text-sm text-ink"
                      />
                    </label>
                  </div>

                  <div className="flex flex-wrap justify-between gap-2">
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => handleAiQa(inspecting.id)}
                      className="btn-quiet text-xs"
                    >
                      先跑 DeepSeek 质检
                    </button>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => submitManualReview(inspecting.id, "reject", false)}
                        className="rounded-full bg-terracotta-soft px-4 py-2 text-xs font-medium text-terracotta hover:bg-terracotta hover:text-white"
                      >
                        归档拒绝
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => submitManualReview(inspecting.id, "needs_revision", false)}
                        className="btn-quiet text-xs"
                      >
                        打回待修
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => submitManualReview(inspecting.id, "approve", true)}
                        className="btn-primary text-xs"
                      >
                        人工通过并上架 (#{reviewRank})
                      </button>
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
