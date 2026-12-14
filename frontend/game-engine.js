(function attachGameEngine(root, factory) {
  const engine = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = engine;
  } else {
    root.XmetaiGameEngine = engine;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function createGameEngine() {
  const CHALLENGE_WINDOW_FACTOR = 0.85;
  const PROGRESS_VERSION = 1;

  function currentStage(state) {
    return state.level.stages[state.stageIndex] || null;
  }

  function currentTask(state) {
    const stage = currentStage(state);
    return stage?.tasks?.[state.taskIndex] || null;
  }

  function totalTaskCount(level) {
    return (level?.stages || []).reduce(
      (total, stage) => total + (stage.tasks?.length || 0),
      0,
    );
  }

  function createSession(level, options = {}) {
    return {
      level,
      challenge: Boolean(options.challenge),
      seed: Number.isFinite(Number(options.seed)) ? Number(options.seed) : 0,
      stageIndex: 0,
      taskIndex: 0,
      penalties: { prep: 0, heat: 0, season: 0, plate: 0 },
      feedback: null,
      completed: false,
      result: null,
    };
  }

  function cloneSession(state) {
    return {
      ...state,
      penalties: { ...state.penalties },
      feedback: state.feedback ? { ...state.feedback } : null,
      result: state.result
        ? {
            ...state.result,
            stageScores: { ...state.result.stageScores },
          }
        : null,
    };
  }

  function getStageScores(state) {
    const scores = {};
    for (const stage of state.level.stages) {
      const base = Number(stage.points || 0);
      scores[stage.id] = Math.max(0, base - Number(state.penalties[stage.id] || 0));
    }
    return scores;
  }

  function starsFor(total, completed = true) {
    if (!completed) return 0;
    if (total >= 90) return 3;
    if (total >= 75) return 2;
    return 1;
  }

  function timingWindow(task, challenge = false) {
    const factor = challenge ? CHALLENGE_WINDOW_FACTOR : 1;
    return {
      perfectMs: Math.round(Number(task.perfect_ms) * factor),
      okMs: Math.round(Number(task.ok_ms) * factor),
      limitMs: Math.round(Number(task.limit_ms) * factor),
    };
  }

  function hashKey(value) {
    let hash = 2166136261;
    for (const character of String(value)) {
      hash ^= character.charCodeAt(0);
      hash = Math.imul(hash, 16777619);
    }
    return hash >>> 0 || 1;
  }

  function seededShuffle(items, key, enabled) {
    const output = items.slice();
    if (!enabled || output.length < 2) return output;
    let random = hashKey(key);
    for (let index = output.length - 1; index > 0; index -= 1) {
      random ^= random << 13;
      random ^= random >>> 17;
      random ^= random << 5;
      random >>>= 0;
      const swapIndex = random % (index + 1);
      [output[index], output[swapIndex]] = [output[swapIndex], output[index]];
    }
    if (output.every((item, index) => item === items[index])) {
      output.push(output.shift());
    }
    return output;
  }

  function presentTask(state, options = {}) {
    const task = currentTask(state);
    if (!task) return null;
    const challenge =
      typeof options.challenge === "boolean" ? options.challenge : state.challenge;
    const seedKey = `${state.seed}:${task.id}`;
    const view = {
      id: task.id,
      kind: task.kind,
      prompt: task.prompt,
    };

    if (task.kind === "choice") {
      view.options = seededShuffle(task.options, `${seedKey}:options`, challenge).map(
        (option) => {
          const next = { ...option };
          if (challenge) delete next.amount;
          return next;
        },
      );
    } else if (task.kind === "sort") {
      view.items = seededShuffle(task.items, `${seedKey}:items`, challenge);
    } else if (task.kind === "hold") {
      view.hold_label = task.hold_label;
      view.duration_ms = task.duration_ms;
    } else if (task.kind === "timing") {
      view.action_label = task.action_label;
      view.window = timingWindow(task, challenge);
    }

    return view;
  }

  function nextPenalty(state) {
    const stage = currentStage(state);
    return Math.ceil(Number(stage?.points || 0) * 0.2);
  }

  function withPenalty(state, task, status, message) {
    const stage = currentStage(state);
    const next = cloneSession(state);
    next.penalties[stage.id] =
      Number(next.penalties[stage.id] || 0) + nextPenalty(state);
    next.feedback = {
      status,
      message,
      explanation: task.explanation,
      penalty: nextPenalty(state),
    };
    return next;
  }

  function buildResult(state) {
    const stageScores = getStageScores(state);
    const total = Object.values(stageScores).reduce(
      (sum, score) => sum + score,
      0,
    );
    let largestLost = 0;
    let improvement = "";
    for (const stage of state.level.stages) {
      const lost = Number(stage.points || 0) - Number(stageScores[stage.id] || 0);
      if (lost > largestLost) {
        largestLost = lost;
        improvement = stage.improvement || "";
      }
    }
    return {
      total,
      stars: starsFor(total, true),
      stageScores,
      improvement,
    };
  }

  function advance(state, task, status, message) {
    const next = cloneSession(state);
    next.feedback = {
      status,
      message,
      explanation: task.explanation,
      penalty: 0,
    };
    const stage = state.level.stages[state.stageIndex];
    if (state.taskIndex + 1 < stage.tasks.length) {
      next.taskIndex = state.taskIndex + 1;
      return next;
    }
    if (state.stageIndex + 1 < state.level.stages.length) {
      next.stageIndex = state.stageIndex + 1;
      next.taskIndex = 0;
      return next;
    }
    next.completed = true;
    next.result = buildResult(next);
    return next;
  }

  function sameOrder(left, right) {
    return (
      Array.isArray(left) &&
      Array.isArray(right) &&
      left.length === right.length &&
      left.every((value, index) => value === right[index])
    );
  }

  function submitTask(state, response = {}) {
    if (!state || state.completed) return state;
    const task = currentTask(state);
    if (!task) return state;

    if (task.kind === "choice") {
      if (response.optionId === task.correct_option) {
        return advance(state, task, "correct", "选对了，这一步完成。");
      }
      return withPenalty(state, task, "wrong", "这一步不对，换个选项再试。");
    }

    if (task.kind === "sort") {
      if (sameOrder(response.order, task.correct_order)) {
        return advance(state, task, "correct", "顺序正确，灶台继续。");
      }
      return withPenalty(state, task, "wrong", "顺序还不对，调整后可以重试。");
    }

    if (task.kind === "hold") {
      const heldMs = Number(response.heldMs || 0);
      if (heldMs >= Number(task.duration_ms || 0)) {
        return advance(state, task, "correct", "力度和时间都刚刚好。");
      }
      return withPenalty(state, task, "wrong", "松手太早，按住再稳一会儿。");
    }

    if (task.kind === "timing") {
      const window = timingWindow(task, state.challenge);
      const elapsedMs = Math.max(0, Number(response.elapsedMs || 0));
      if (elapsedMs <= window.perfectMs) {
        return advance(state, task, "perfect", "完美时机，火候正好。");
      }
      if (elapsedMs <= window.okMs) {
        return advance(state, task, "ok", "合格，及时完成了这一步。");
      }
      return withPenalty(
        state,
        task,
        "timeout",
        "时机超时了，这一阶段扣分后可以重试。",
      );
    }

    return withPenalty(state, task, "wrong", "这个操作还没有完成。");
  }

  function emptyProgress() {
    return { version: PROGRESS_VERSION, byRecipe: {} };
  }

  function normalizeProgress(progress) {
    if (!progress || typeof progress !== "object") return emptyProgress();
    return {
      version: PROGRESS_VERSION,
      byRecipe:
        progress.byRecipe && typeof progress.byRecipe === "object"
          ? { ...progress.byRecipe }
          : {},
    };
  }

  function getBest(progress, recipeId) {
    const normalized = normalizeProgress(progress);
    const entry = normalized.byRecipe[recipeId];
    if (!entry) {
      return {
        bestScore: 0,
        bestStars: 0,
        completed: false,
        challengeUnlocked: false,
        playCount: 0,
      };
    }
    return {
      bestScore: Number(entry.bestScore || 0),
      bestStars: Number(entry.bestStars || 0),
      completed: Boolean(entry.completed),
      challengeUnlocked: Boolean(entry.challengeUnlocked),
      playCount: Number(entry.playCount || 0),
    };
  }

  function updateProgress(progress, level, result) {
    const normalized = normalizeProgress(progress);
    const recipeId = String(level.recipe_id || level.level_key);
    const existing = getBest(normalized, recipeId);
    const total = Number(result.total || 0);
    const stars = Number(result.stars || starsFor(total, true));
    const isHigher = !existing.completed || total > existing.bestScore;
    const entry = {
      bestScore: isHigher ? total : existing.bestScore,
      bestStars: isHigher ? stars : existing.bestStars,
      completed: true,
      challengeUnlocked: true,
      playCount: existing.playCount + 1,
    };
    return {
      version: PROGRESS_VERSION,
      byRecipe: {
        ...normalized.byRecipe,
        [recipeId]: entry,
      },
    };
  }

  function isChallengeUnlocked(progress, recipeId) {
    return getBest(progress, recipeId).challengeUnlocked;
  }

  function resetProgress() {
    return emptyProgress();
  }

  return {
    CHALLENGE_WINDOW_FACTOR,
    createSession,
    currentStage,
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
  };
});
