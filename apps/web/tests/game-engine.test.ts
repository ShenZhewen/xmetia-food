import { describe, expect, it } from "vitest";
import {
  computeStars,
  createInitialGameState,
  submitAnswer,
} from "../src/engines/game-engine";
import type { GameLevel } from "../src/lib/types";

const SAMPLE_LEVEL: GameLevel = {
  id: "lvl-1",
  level_key: "tomato-eggs-savory",
  recipe_id: "rec-1",
  recipe_slug: "tomato-eggs",
  level_version: 1,
  title: "番茄炒蛋",
  subtitle: "家常咸鲜",
  difficulty: "简单",
  estimated_seconds: 150,
  sort_order: 1,
  reviewed_by: "test",
  review_notes: "",
  user_best_score: null,
  user_best_stars: null,
  config: {
    stages: [
      {
        id: "prep",
        name: "备菜",
        points: 50,
        improvement: "备齐再开火",
        tasks: [
          {
            id: "t1",
            kind: "choice",
            prompt: "鸡蛋液加什么？",
            options: [
              { id: "salt", label: "一小撮盐" },
              { id: "vinegar", label: "香醋" },
            ],
            correct_option: "salt",
            explanation: "先加一小撮盐打底",
          },
          {
            id: "t2",
            kind: "sort",
            prompt: "排好备菜顺序",
            correct_order: ["cut", "beat"],
            explanation: "先切番茄再打蛋",
          },
        ],
      },
    ],
  },
};

describe("Cooking Game Engine (TS)", () => {
  it("penalizes wrong answers and completes on correct sequence", () => {
    let state = createInitialGameState(SAMPLE_LEVEL, "normal", 1000);
    const wrong = submitAnswer(state, "vinegar", 2000);
    expect(wrong.ok).toBe(false);
    expect(wrong.penalty).toBe(8);
    expect(wrong.nextState.score).toBe(92);
    expect(wrong.nextState.taskIndex).toBe(0);

    state = wrong.nextState;
    const right1 = submitAnswer(state, "salt", 3000);
    expect(right1.ok).toBe(true);
    expect(right1.nextState.taskIndex).toBe(1);

    const right2 = submitAnswer(right1.nextState, ["cut", "beat"], 5000);
    expect(right2.ok).toBe(true);
    expect(right2.nextState.completed).toBe(true);
    expect(computeStars(right2.nextState.score)).toBe(3);
  });

  it("applies stricter penalty and advances on mistake in challenge mode", () => {
    const state = createInitialGameState(SAMPLE_LEVEL, "challenge", 1000);
    const wrong = submitAnswer(state, "vinegar", 2000);
    expect(wrong.penalty).toBe(12);
    expect(wrong.nextState.score).toBe(88);
    expect(wrong.nextState.taskIndex).toBe(1);
    expect(computeStars(88)).toBe(2);
  });
});
