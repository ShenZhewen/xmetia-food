const test = require("node:test");
const assert = require("node:assert/strict");

const {
  createSession,
  currentTask,
  emptyProgress,
  getBest,
  getStageScores,
  isChallengeUnlocked,
  presentTask,
  resetProgress,
  starsFor,
  submitTask,
  timingWindow,
  totalTaskCount,
  updateProgress,
} = require("../game-engine.js");

function sampleLevel() {
  return {
    level_key: "sample-level",
    recipe_id: "sample-recipe",
    version: 1,
    title: "测试菜",
    subtitle: "基础做法",
    difficulty: "简单",
    stages: [
      {
        id: "prep",
        name: "备菜",
        points: 25,
        improvement: "备菜先看清单再动手。",
        tasks: [
          {
            id: "prep-choice",
            kind: "choice",
            prompt: "先切什么？",
            options: [
              { id: "a", label: "番茄", amount: "2个" },
              { id: "b", label: "鸡蛋", amount: "3个" },
              { id: "c", label: "葱", amount: "1根" },
            ],
            correct_option: "a",
            explanation: "先切番茄，再处理其他材料。",
          },
        ],
      },
      {
        id: "heat",
        name: "火候",
        points: 30,
        improvement: "蛋液刚凝固就盛出。",
        tasks: [
          {
            id: "heat-timing",
            kind: "timing",
            prompt: "什么时候盛出？",
            action_label: "现在盛出",
            perfect_ms: 500,
            ok_ms: 1000,
            limit_ms: 1800,
            explanation: "蛋液刚凝固就盛出。",
          },
        ],
      },
      {
        id: "season",
        name: "调味",
        points: 25,
        improvement: "先炒出汁再调味。",
        tasks: [
          {
            id: "season-sort",
            kind: "sort",
            prompt: "排好调味顺序",
            items: [
              { id: "b", label: "下番茄" },
              { id: "a", label: "补油" },
              { id: "c", label: "加盐" },
            ],
            correct_order: ["a", "b", "c"],
            explanation: "补油后下番茄，最后加盐。",
          },
        ],
      },
      {
        id: "plate",
        name: "出餐",
        points: 20,
        improvement: "翻匀后立即出锅。",
        tasks: [
          {
            id: "plate-hold",
            kind: "hold",
            prompt: "按住翻匀",
            hold_label: "按住",
            duration_ms: 1000,
            explanation: "翻匀后立即出锅。",
          },
        ],
      },
    ],
  };
}

function advanceToHeat(level, options = {}) {
  return submitTask(createSession(level, options), { optionId: "a" });
}

function advanceToSeason(level, options = {}) {
  const heat = advanceToHeat(level, options);
  return submitTask(heat, { elapsedMs: 300 });
}

function advanceToPlate(level, options = {}) {
  const season = advanceToSeason(level, options);
  return submitTask(season, { order: ["a", "b", "c"] });
}

test("new session starts at prep with full four-stage scores", () => {
  const state = createSession(sampleLevel());

  assert.equal(currentTask(state).id, "prep-choice");
  assert.deepEqual(getStageScores(state), {
    prep: 25,
    heat: 30,
    season: 25,
    plate: 20,
  });
  assert.equal(totalTaskCount(sampleLevel()), 4);
  assert.equal(state.completed, false);
});

test("correct choices, timing, sorting and holding complete the level at 100", () => {
  const level = sampleLevel();
  const prepared = createSession(level);
  const heated = submitTask(prepared, { optionId: "a" });
  const seasoned = submitTask(heated, { elapsedMs: 300 });
  const plated = submitTask(seasoned, { order: ["a", "b", "c"] });
  const completed = submitTask(plated, { heldMs: 1000 });

  assert.equal(completed.completed, true);
  assert.equal(completed.result.total, 100);
  assert.equal(completed.result.stars, 3);
  assert.deepEqual(completed.result.stageScores, {
    prep: 25,
    heat: 30,
    season: 25,
    plate: 20,
  });
  assert.equal(completed.result.improvement, "");
});

test("wrong choice deducts 20 percent of the stage and allows retry in place", () => {
  const state = createSession(sampleLevel());

  const retried = submitTask(state, { optionId: "b" });

  assert.equal(retried.stageIndex, 0);
  assert.equal(retried.taskIndex, 0);
  assert.equal(getStageScores(retried).prep, 20);
  assert.equal(retried.feedback.status, "wrong");
  assert.equal(retried.feedback.explanation, "先切番茄，再处理其他材料。");
});

test("repeated mistakes continue reducing the same stage but never go below zero", () => {
  let state = createSession(sampleLevel());

  for (let attempt = 0; attempt < 6; attempt += 1) {
    state = submitTask(state, { optionId: "wrong" });
  }

  assert.equal(getStageScores(state).prep, 0);
  const recovered = submitTask(state, { optionId: "a" });
  assert.equal(currentTask(recovered).id, "heat-timing");
  assert.equal(recovered.completed, false);
});

test("timing awards perfect and okay without penalty, while timeout deducts 20 percent", () => {
  const level = sampleLevel();
  const perfectState = advanceToHeat(level);
  const perfect = submitTask(perfectState, { elapsedMs: 500 });
  assert.equal(perfect.feedback.status, "perfect");
  assert.equal(getStageScores(perfect).heat, 30);
  assert.equal(currentTask(perfect).id, "season-sort");

  const ready = advanceToHeat(level);
  const okay = submitTask(ready, { elapsedMs: 900 });
  assert.equal(okay.feedback.status, "ok");
  assert.equal(getStageScores(okay).heat, 30);

  const late = submitTask(ready, { elapsedMs: 1801 });
  assert.equal(late.feedback.status, "timeout");
  assert.equal(late.taskIndex, 0);
  assert.equal(getStageScores(late).heat, 24);
  const retry = submitTask(late, { elapsedMs: 400 });
  assert.equal(retry.feedback.status, "perfect");
});

test("challenge mode shortens every timing window by 15 percent", () => {
  const task = sampleLevel().stages[1].tasks[0];

  assert.deepEqual(timingWindow(task, false), {
    perfectMs: 500,
    okMs: 1000,
    limitMs: 1800,
  });
  assert.deepEqual(timingWindow(task, true), {
    perfectMs: 425,
    okMs: 850,
    limitMs: 1530,
  });
});

test("sort cards must match the exact order and wrong order deducts the stage", () => {
  const ready = advanceToSeason(sampleLevel());

  const wrong = submitTask(ready, { order: ["b", "a", "c"] });

  assert.equal(wrong.feedback.status, "wrong");
  assert.equal(getStageScores(wrong).season, 20);
  assert.equal(currentTask(wrong).id, "season-sort");

  const correct = submitTask(wrong, { order: ["a", "b", "c"] });
  assert.equal(correct.taskIndex, 0);
  assert.equal(correct.stageIndex, 3);
});

test("hold requires enough held time; a short press can be corrected in place", () => {
  const ready = advanceToPlate(sampleLevel());

  const short = submitTask(ready, { heldMs: 600 });
  assert.equal(short.feedback.status, "wrong");
  assert.equal(short.completed, false);
  assert.equal(getStageScores(short).plate, 16);

  const complete = submitTask(short, { heldMs: 1000 });
  assert.equal(complete.completed, true);
  assert.equal(complete.result.total, 96);
});

test("star boundaries are 90 for three stars and 75 for two stars", () => {
  assert.equal(starsFor(100, true), 3);
  assert.equal(starsFor(90, true), 3);
  assert.equal(starsFor(89, true), 2);
  assert.equal(starsFor(75, true), 2);
  assert.equal(starsFor(74, true), 1);
  assert.equal(starsFor(0, true), 1);
  assert.equal(starsFor(100, false), 0);
});

test("challenge presentation shuffles card positions and hides numeric amounts", () => {
  const level = sampleLevel();
  const regular = presentTask(createSession(level), {});
  const challengeState = createSession(level, { challenge: true, seed: 7 });
  const challengePrep = presentTask(challengeState, {});

  assert.deepEqual(
    regular.options.map((item) => item.id),
    ["a", "b", "c"],
  );
  assert.equal(regular.options[0].amount, "2个");
  assert.ok(challengePrep.options.every((item) => !("amount" in item)));
  assert.deepEqual(
    [...challengePrep.options.map((item) => item.id)].sort(),
    ["a", "b", "c"],
  );
  assert.equal("correct_option" in challengePrep, false);

  const challengeSeason = advanceToSeason(level, { challenge: true, seed: 7 });
  const challengeSort = presentTask(challengeSeason, {});
  assert.deepEqual(
    [...challengeSort.items.map((item) => item.id)].sort(),
    ["a", "b", "c"],
  );
  assert.equal("correct_order" in challengeSort, false);
  assert.notDeepEqual(
    challengeSort.items.map((item) => item.id),
    seasonRawOrder(),
  );
  const accepted = submitTask(challengeSeason, { order: ["a", "b", "c"] });
  assert.equal(accepted.stageIndex, 3);
});

function seasonRawOrder() {
  return sampleLevel().stages[2].tasks[0].items.map((item) => item.id);
}

test("result names the stage with the largest lost score as the key improvement", () => {
  const level = sampleLevel();
  const prepMistake = submitTask(createSession(level), { optionId: "bad" });
  const heatMistake = submitTask(
    submitTask(prepMistake, { optionId: "a" }),
    { elapsedMs: 1900 },
  );
  const seasoned = submitTask(heatMistake, { elapsedMs: 300 });
  const plated = submitTask(seasoned, { order: ["a", "b", "c"] });
  const completed = submitTask(plated, { heldMs: 1000 });

  assert.equal(completed.result.improvement, "蛋液刚凝固就盛出。");
  assert.equal(completed.result.total, 89);
  assert.equal(completed.result.stars, 2);
});

test("best score is stored per concrete recipe and first completion unlocks challenge", () => {
  const progress = emptyProgress();
  assert.equal(isChallengeUnlocked(progress, "sample-recipe"), false);

  const first = updateProgress(progress, sampleLevel(), {
    total: 80,
    stars: 2,
  });
  assert.equal(isChallengeUnlocked(first, "sample-recipe"), true);
  assert.deepEqual(getBest(first, "sample-recipe"), {
    bestScore: 80,
    bestStars: 2,
    completed: true,
    challengeUnlocked: true,
    playCount: 1,
  });

  const lower = updateProgress(first, sampleLevel(), {
    total: 72,
    stars: 1,
  });
  assert.equal(getBest(lower, "sample-recipe").bestScore, 80);
  assert.equal(getBest(lower, "sample-recipe").bestStars, 2);
  assert.equal(getBest(lower, "sample-recipe").playCount, 2);

  const higher = updateProgress(lower, sampleLevel(), {
    total: 94,
    stars: 3,
  });
  assert.equal(getBest(higher, "sample-recipe").bestScore, 94);
  assert.equal(getBest(higher, "sample-recipe").bestStars, 3);
  assert.deepEqual(resetProgress(), emptyProgress());
});
