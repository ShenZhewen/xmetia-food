"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

interface AdminRecipe {
  id: string;
  slug: string;
  name: string;
  variant_name: string;
  status: string;
  published_rank: number | null;
  review_score: number;
  source_code: string | null;
}

interface AdminJob {
  id: string;
  job_type: string;
  target: string;
  status: string;
  created_at: string;
}

export default function AdminPage() {
  const [recipes, setRecipes] = useState<AdminRecipe[]>([]);
  const [jobs, setJobs] = useState<AdminJob[]>([]);
  const [target, setTarget] = useState("888道家常菜配方大全");
  const [jobType, setJobType] = useState("local_import");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadData() {
    setError("");
    try {
      const [recRes, jobRes] = await Promise.all([
        apiFetch<{ items: AdminRecipe[] }>("/admin/recipes?limit=50"),
        apiFetch<{ items: AdminJob[] }>("/admin/ingestion/jobs?limit=20"),
      ]);
      setRecipes(recRes.items || []);
      setJobs(jobRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "需要编辑或管理员权限才能访问此页面");
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  async function handlePublish(recipeId: string, rank: number) {
    try {
      await apiFetch(`/admin/recipes/${recipeId}/review`, {
        method: "POST",
        body: JSON.stringify({
          verdict: "approve",
          review_score: 95,
          published_rank: rank,
          rationale: "后台审核通过",
          publish: true,
        }),
      });
      setNotice("已更新发布排名并刷新缓存");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败");
    }
  }

  async function handleAiQa(recipeId: string) {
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
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI 质检失败");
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
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "任务创建失败");
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <p className="text-xs font-medium tracking-[0.18em] text-terracotta">ADMIN WORKBENCH</p>
        <h1 className="mt-1 font-serif text-3xl font-bold text-ink">内容审核与导入工作台</h1>
      </div>

      {error && (
        <div className="rounded-xl bg-terracotta-soft p-4 text-sm text-terracotta">{error}</div>
      )}
      {notice && (
        <div className="rounded-xl bg-forest-mist p-4 text-sm text-forest">{notice}</div>
      )}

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

      <section className="paper-card p-6">
        <h2 className="font-serif text-lg font-bold text-ink">菜谱做法审核与发布排名（1–4）</h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#e5dccb] text-xs text-ink-muted">
              <tr>
                <th className="py-2">菜名 / 变体</th>
                <th className="py-2">状态</th>
                <th className="py-2">排名</th>
                <th className="py-2">评分</th>
                <th className="py-2">快捷发布</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#f0e9db]">
              {recipes.map((r) => (
                <tr key={r.id}>
                  <td className="py-2.5 font-medium">
                    {r.name} <span className="text-xs text-ink-muted">({r.variant_name})</span>
                  </td>
                  <td className="py-2.5 text-xs">{r.status}</td>
                  <td className="py-2.5 text-xs">{r.published_rank ?? "—"}</td>
                  <td className="py-2.5 text-xs">{r.review_score}</td>
                  <td className="py-2.5 flex gap-2">
                    <button
                      type="button"
                      onClick={() => handleAiQa(r.id)}
                      className="rounded-full bg-paper-warm px-3 py-1 text-xs text-ink hover:bg-terracotta hover:text-white"
                    >
                      DeepSeek 质检
                    </button>
                    <button
                      type="button"
                      onClick={() => handlePublish(r.id, r.published_rank || 1)}
                      className="rounded-full bg-forest-mist px-3 py-1 text-xs text-forest hover:bg-forest hover:text-paper"
                    >
                      审核通过
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
