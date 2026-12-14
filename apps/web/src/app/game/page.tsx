"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  computeStars,
  createInitialGameState,
  getCurrentStage,
  getCurrentTask,
  submitAnswer,
  type GameMode,
  type GameState,
} from "@/engines/game-engine";
import { kitchenAudio } from "@/engines/web-audio";
import { apiFetch } from "@/lib/api";
import type { GameLevel, LeaderboardEntry } from "@/lib/types";

export default function GamePage() {
  const [levels, setLevels] = useState<GameLevel[]>([]);
  const [mode, setMode] = useState<GameMode>("normal");
  const [state, setState] = useState<GameState | null>(null);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const [sortSelection, setSortSelection] = useState<string[]>([]);
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[]>([]);
  const [saveMessage, setSaveMessage] = useState("");

  useEffect(() => {
    apiFetch<GameLevel[]>("/game/levels")
      .then(setLevels)
      .catch(() => {});
  }, []);

  function startLevel(level: GameLevel) {
    setState(createInitialGameState(level, mode));
    setFeedback(null);
    setSortSelection([]);
    setSaveMessage("");
    apiFetch<LeaderboardEntry[]>(`/game/levels/${level.id}/leaderboard?mode=${mode}`)
      .then(setLeaderboard)
      .catch(() => setLeaderboard([]));
  }

  async function handleAnswer(answer: unknown) {
    if (!state) return;
    const result = submitAnswer(state, answer);
    setState(result.nextState);
    setSortSelection([]);
    setFeedback({ ok: result.ok, text: result.explanation });

    if (result.nextState.completed) {
      kitchenAudio.playComplete();
      const stars = computeStars(result.nextState.score);
      const elapsed = Math.max(
        1000,
        (result.nextState.finishedAt || Date.now()) - result.nextState.startedAt,
      );
      try {
        const res = await apiFetch<{ saved_to_cloud: boolean; is_new_best: boolean }>(
          "/game/runs",
          {
            method: "POST",
            body: JSON.stringify({
              level_id: result.nextState.level.id,
              mode: result.nextState.mode,
              score: result.nextState.score,
              stars,
              mistakes_count: result.nextState.mistakes.length,
              elapsed_ms: elapsed,
            }),
          },
        );
        setSaveMessage(
          res.saved_to_cloud
            ? res.is_new_best
              ? "已同步云端，刷新了个人最佳纪录！"
              : "成绩已同步到云端档案。"
            : "游客成绩已记录，登录后可上榜并永久同步。",
        );
        const board = await apiFetch<LeaderboardEntry[]>(
          `/game/levels/${result.nextState.level.id}/leaderboard?mode=${result.nextState.mode}`,
        );
        setLeaderboard(board);
      } catch {
        setSaveMessage("本地结算完成。");
      }
    } else if (result.ok) {
      kitchenAudio.playSuccess();
    } else {
      kitchenAudio.playError();
    }
  }

  const stage = state ? getCurrentStage(state) : null;
  const task = state ? getCurrentTask(state) : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-[0.18em] text-forest">COOKING PRACTICE</p>
          <h1 className="mt-1 font-serif text-3xl font-bold text-ink">做菜小游戏</h1>
          <p className="mt-1 text-sm text-ink-muted">
            备菜、火候、调味、出餐四阶段互动闯关，纯 TypeScript 状态机 + Web Audio 合成音效 + 云端排行榜。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMode("normal")}
            className={`rounded-full px-3.5 py-1.5 text-xs ${
              mode === "normal" ? "bg-forest text-paper" : "bg-paper-warm text-ink-muted"
            }`}
          >
            练习模式
          </button>
          <button
            type="button"
            onClick={() => setMode("challenge")}
            className={`rounded-full px-3.5 py-1.5 text-xs ${
              mode === "challenge" ? "bg-terracotta text-white" : "bg-paper-warm text-ink-muted"
            }`}
          >
            挑战模式（扣分更严）
          </button>
        </div>
      </div>

      {!state ? (
        <div className="grid gap-5 sm:grid-cols-2">
          {levels.map((lvl) => (
            <div key={lvl.id} className="paper-card flex flex-col justify-between p-6">
              <div>
                <div className="flex items-center justify-between text-xs text-ink-muted">
                  <span className="rounded-full bg-forest-mist px-2.5 py-0.5 text-forest">
                    {lvl.difficulty}
                  </span>
                  <span>约 {Math.round(lvl.estimated_seconds / 60)} 分钟</span>
                </div>
                <h2 className="mt-3 font-serif text-xl font-bold text-ink">
                  {lvl.title} · {lvl.subtitle}
                </h2>
                <p className="mt-1 text-xs text-ink-muted">{lvl.review_notes}</p>
                {lvl.user_best_score !== null && (
                  <p className="mt-3 text-xs font-medium text-forest">
                    云端最佳：{lvl.user_best_score} 分（{"★".repeat(lvl.user_best_stars || 0)}）
                  </p>
                )}
              </div>
              <div className="mt-5 flex items-center justify-between">
                <Link
                  href={`/recipes/${lvl.recipe_slug}`}
                  className="text-xs text-ink-muted hover:text-forest hover:underline"
                >
                  先看原菜谱 ↗
                </Link>
                <button type="button" onClick={() => startLevel(lvl)} className="btn-primary">
                  开始闯关
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="paper-card space-y-5 p-6 lg:col-span-8">
            <div className="flex items-center justify-between border-b border-[#ebe3d3] pb-3">
              <div>
                <strong className="font-serif text-xl text-ink">
                  {state.level.title}（{state.level.subtitle}）
                </strong>
                {stage && (
                  <span className="ml-3 rounded-full bg-forest-mist px-2.5 py-0.5 text-xs text-forest">
                    阶段 {state.stageIndex + 1}：{stage.name}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-3 text-sm">
                <span className="font-bold text-forest">{state.score} 分</span>
                <button type="button" onClick={() => setState(null)} className="text-xs text-ink-muted hover:text-ink">
                  退出关卡
                </button>
              </div>
            </div>

            {state.completed ? (
              <div className="space-y-4 py-6 text-center">
                <p className="text-4xl">
                  {"★".repeat(computeStars(state.score))}
                  {"☆".repeat(3 - computeStars(state.score))}
                </p>
                <h2 className="font-serif text-2xl font-bold text-ink">
                  出餐完成！得分 {state.score}
                </h2>
                {saveMessage && <p className="text-sm text-forest">{saveMessage}</p>}
                <div className="flex justify-center gap-3 pt-2">
                  <button type="button" onClick={() => startLevel(state.level)} className="btn-primary">
                    再做一次
                  </button>
                  <button type="button" onClick={() => setState(null)} className="btn-quiet">
                    返回选关
                  </button>
                </div>
              </div>
            ) : task ? (
              <div className="space-y-4">
                <p className="text-base font-medium text-ink">{task.prompt}</p>

                {task.kind === "choice" && task.options && (
                  <div className="grid gap-3 sm:grid-cols-3">
                    {task.options.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => handleAnswer(opt.id)}
                        className="rounded-xl border border-[#dfd6c5] bg-paper p-4 text-left transition hover:border-forest hover:bg-forest-mist/40"
                      >
                        <span className="text-xl">{opt.icon || "🍳"}</span>
                        <strong className="mt-2 block text-sm text-ink">{opt.label}</strong>
                        {opt.amount && (
                          <span className="text-xs text-ink-muted">{opt.amount}</span>
                        )}
                      </button>
                    ))}
                  </div>
                )}

                {task.kind === "sort" && task.items && (
                  <div className="space-y-3">
                    <div className="flex flex-wrap gap-2">
                      {task.items.map((item) => {
                        const selectedIdx = sortSelection.indexOf(item.id);
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() =>
                              setSortSelection((prev) =>
                                prev.includes(item.id)
                                  ? prev.filter((x) => x !== item.id)
                                  : [...prev, item.id],
                              )
                            }
                            className={`rounded-xl border px-4 py-2.5 text-sm transition ${
                              selectedIdx >= 0
                                ? "border-forest bg-forest text-paper"
                                : "border-[#dfd6c5] bg-paper text-ink"
                            }`}
                          >
                            {selectedIdx >= 0 ? `${selectedIdx + 1}. ` : ""}
                            {item.icon} {item.label}
                          </button>
                        );
                      })}
                    </div>
                    <button
                      type="button"
                      disabled={sortSelection.length !== task.items.length}
                      onClick={() => handleAnswer(sortSelection)}
                      className="btn-primary"
                    >
                      确认顺序
                    </button>
                  </div>
                )}

                {(task.kind === "hold" || task.kind === "timing") && (
                  <button
                    type="button"
                    onClick={() => handleAnswer(true)}
                    className="btn-primary"
                  >
                    {task.hold_label || task.action_label || "执行操作"}
                  </button>
                )}
              </div>
            ) : null}

            {feedback && (
              <div
                className={`rounded-xl p-3.5 text-sm ${
                  feedback.ok
                    ? "bg-forest-mist text-forest"
                    : "bg-terracotta-soft text-terracotta"
                }`}
              >
                <strong>{feedback.ok ? "✓ 操作准确：" : "✕ 火候偏差："}</strong>
                {feedback.text}
              </div>
            )}
          </div>

          <aside className="paper-card p-5 lg:col-span-4">
            <h3 className="font-serif text-lg font-bold text-ink">本关排行榜</h3>
            {leaderboard.length === 0 ? (
              <p className="mt-3 text-xs text-ink-muted">暂无上榜记录，登录后通关即可成为第一名！</p>
            ) : (
              <ol className="mt-3 space-y-2 text-sm">
                {leaderboard.map((entry) => (
                  <li
                    key={entry.rank}
                    className="flex items-center justify-between rounded-lg bg-paper px-3 py-2"
                  >
                    <span>
                      <strong className="mr-2 text-forest">#{entry.rank}</strong>
                      {entry.display_name}
                    </span>
                    <span className="text-xs font-medium text-ink-muted">
                      {entry.best_score} 分 · {"★".repeat(entry.best_stars)}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
