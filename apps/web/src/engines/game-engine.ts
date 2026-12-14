import type { GameLevel, GameStage, GameTask } from "@/lib/types";

export type GameMode = "normal" | "challenge";

export interface MistakeRecord {
  stageId: string;
  taskId: string;
  prompt: string;
  explanation: string;
  penalty: number;
}

export interface GameState {
  level: GameLevel;
  mode: GameMode;
  stageIndex: number;
  taskIndex: number;
  score: number;
  mistakes: MistakeRecord[];
  startedAt: number;
  finishedAt: number | null;
  completed: boolean;
}

export function createInitialGameState(
  level: GameLevel,
  mode: GameMode = "normal",
  nowMs: number = Date.now(),
): GameState {
  return {
    level,
    mode,
    stageIndex: 0,
    taskIndex: 0,
    score: 100,
    mistakes: [],
    startedAt: nowMs,
    finishedAt: null,
    completed: false,
  };
}

export function getCurrentStage(state: GameState): GameStage | null {
  return state.level.config.stages[state.stageIndex] ?? null;
}

export function getCurrentTask(state: GameState): GameTask | null {
  const stage = getCurrentStage(state);
  if (!stage) return null;
  return stage.tasks[state.taskIndex] ?? null;
}

export function computeStars(score: number): number {
  if (score >= 90) return 3;
  if (score >= 75) return 2;
  if (score >= 60) return 1;
  return 0;
}

export function evaluateTaskAnswer(
  task: GameTask,
  answer: unknown,
): { ok: boolean; explanation: string } {
  if (task.kind === "choice") {
    return {
      ok: String(answer) === String(task.correct_option),
      explanation: task.explanation,
    };
  }
  if (task.kind === "sort") {
    const submitted = Array.isArray(answer) ? answer.map(String) : [];
    const expected = (task.correct_order || []).map(String);
    const ok =
      submitted.length === expected.length &&
      submitted.every((val, idx) => val === expected[idx]);
    return { ok, explanation: task.explanation };
  }
  // hold / timing tasks pass boolean precision evaluation from interactive control
  return {
    ok: Boolean(answer),
    explanation: task.explanation,
  };
}

export function submitAnswer(
  state: GameState,
  answer: unknown,
  nowMs: number = Date.now(),
): { nextState: GameState; ok: boolean; explanation: string; penalty: number } {
  const stage = getCurrentStage(state);
  const task = getCurrentTask(state);
  if (!stage || !task || state.completed) {
    return { nextState: state, ok: false, explanation: "关卡已结束", penalty: 0 };
  }

  const { ok, explanation } = evaluateTaskAnswer(task, answer);
  const penalty = ok ? 0 : state.mode === "challenge" ? 12 : 8;
  const nextScore = Math.max(0, state.score - penalty);
  const nextMistakes = ok
    ? state.mistakes
    : [
        ...state.mistakes,
        {
          stageId: stage.id,
          taskId: task.id,
          prompt: task.prompt,
          explanation,
          penalty,
        },
      ];

  // Advance only on correct answer in normal mode; in challenge mode always advance
  let nextStageIndex = state.stageIndex;
  let nextTaskIndex = state.taskIndex;
  let completed = false;
  let finishedAt = state.finishedAt;

  if (ok || state.mode === "challenge") {
    if (state.taskIndex + 1 < stage.tasks.length) {
      nextTaskIndex = state.taskIndex + 1;
    } else if (state.stageIndex + 1 < state.level.config.stages.length) {
      nextStageIndex = state.stageIndex + 1;
      nextTaskIndex = 0;
    } else {
      completed = true;
      finishedAt = nowMs;
    }
  }

  return {
    nextState: {
      ...state,
      stageIndex: nextStageIndex,
      taskIndex: nextTaskIndex,
      score: nextScore,
      mistakes: nextMistakes,
      completed,
      finishedAt,
    },
    ok,
    explanation,
    penalty,
  };
}
