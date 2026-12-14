(function attachGameUI(root) {
  const engine = root.XmetaiGameEngine;
  if (!engine) return;

  const PROGRESS_KEY = "xmetai-game-progress-v1";
  const MUTE_KEY = "xmetai-game-muted-v1";
  const STAGE_FOOD = {
    prep: "🔪",
    heat: "🔥",
    season: "🧂",
    plate: "🍽️",
  };
  const TASK_KICKERS = {
    choice: "选择正确操作",
    sort: "拖拽卡片，或点按与箭头调整顺序",
    hold: "按住按钮完成动作",
    timing: "盯住指针，在合适时机停下",
  };

  let ready = false;
  let eventsBound = false;
  let audioContext = null;
  const els = {};
  const runtime = {
    timingRaf: 0,
    timingStartedAt: 0,
    timingWindow: null,
    holdRaf: 0,
    holdStartedAt: 0,
    holdActive: false,
    holdDuration: 0,
    taskSignature: "",
    selectedSort: [],
    sortItems: new Map(),
    sortSelectedId: "",
    dragSortId: "",
  };
  const state = {
    levels: [],
    levelByKey: new Map(),
    progress: engine.emptyProgress(),
    muted: false,
    screen: "lobby",
    session: null,
  };

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function reducedMotion() {
    return Boolean(
      root.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    );
  }

  function loadProgress() {
    try {
      const parsed = JSON.parse(localStorage.getItem(PROGRESS_KEY) || "null");
      if (parsed?.version === 1 && parsed.byRecipe && typeof parsed.byRecipe === "object") {
        return parsed;
      }
    } catch {}
    return engine.emptyProgress();
  }

  function saveProgress() {
    try {
      localStorage.setItem(PROGRESS_KEY, JSON.stringify(state.progress));
    } catch {}
  }

  function loadMuted() {
    try {
      return localStorage.getItem(MUTE_KEY) === "true";
    } catch {
      return false;
    }
  }

  function saveMuted() {
    try {
      localStorage.setItem(MUTE_KEY, String(state.muted));
    } catch {}
  }

  function cacheElements() {
    const ids = [
      "gameShell",
      "gameBackButton",
      "gameModePill",
      "gameToolbarSummary",
      "gameMuteButton",
      "gameResetButton",
      "gameLoading",
      "gameLobby",
      "gameLevelGrid",
      "gamePlay",
      "gameStageTrack",
      "gameKitchen",
      "gameKitchenFood",
      "gameKitchenDish",
      "gameKitchenVariant",
      "gameStageName",
      "gameStepCount",
      "gameStageScore",
      "gameProgressFill",
      "gameTaskKicker",
      "gameTaskPrompt",
      "gameTaskBody",
      "gameFeedback",
      "gameResult",
      "gameResultDish",
      "gameResultStars",
      "gameResultTotal",
      "gameResultBest",
      "gameScoreGrid",
      "gameResultAdvice",
      "gameRetryButton",
      "gameChallengeButton",
      "gameNextButton",
      "gameResultLobbyButton",
    ];
    ids.forEach((id) => {
      els[id] = document.getElementById(id);
    });
  }

  function init(options = {}) {
    if (ready) return;
    cacheElements();
    setLevels(options.levels || []);
    state.progress = loadProgress();
    state.muted = loadMuted();
    bindEvents();
    ready = true;
    els.gameLoading.hidden = true;
    if (reducedMotion()) els.gameShell.classList.add("is-reduced-motion");
    render();
  }

  function setLevels(levels) {
    state.levels = Array.isArray(levels) ? levels : [];
    state.levelByKey = new Map(
      state.levels.map((level) => [String(level.level_key), level]),
    );
    if (ready) render();
  }

  function stopTiming() {
    if (runtime.timingRaf) cancelAnimationFrame(runtime.timingRaf);
    runtime.timingRaf = 0;
    runtime.timingStartedAt = 0;
    runtime.timingWindow = null;
  }

  function stopHold() {
    if (runtime.holdRaf) cancelAnimationFrame(runtime.holdRaf);
    runtime.holdRaf = 0;
    runtime.holdActive = false;
    runtime.holdStartedAt = 0;
  }

  function stopLoops() {
    stopTiming();
    stopHold();
  }

  function leave() {
    stopLoops();
  }

  function currentLevel() {
    return state.session?.level || null;
  }

  function resetTaskUi() {
    stopLoops();
    runtime.taskSignature = "";
    runtime.selectedSort = [];
    runtime.sortItems = new Map();
    runtime.sortSelectedId = "";
    runtime.dragSortId = "";
  }

  function playSound(kind) {
    if (state.muted) return;
    const Context = root.AudioContext || root.webkitAudioContext;
    if (!Context) return;
    try {
      if (!audioContext) audioContext = new Context();
      if (audioContext.state === "suspended") audioContext.resume();
      const now = audioContext.currentTime;
      const tone = (frequency, offset, duration, type = "sine", gain = 0.05) => {
        const oscillator = audioContext.createOscillator();
        const volume = audioContext.createGain();
        oscillator.type = type;
        oscillator.frequency.setValueAtTime(frequency, now + offset);
        volume.gain.setValueAtTime(0.0001, now + offset);
        volume.gain.exponentialRampToValueAtTime(gain, now + offset + 0.012);
        volume.gain.exponentialRampToValueAtTime(
          0.0001,
          now + offset + duration,
        );
        oscillator.connect(volume).connect(audioContext.destination);
        oscillator.start(now + offset);
        oscillator.stop(now + offset + duration + 0.02);
      };

      if (kind === "chop") {
        tone(260, 0, 0.06, "square", 0.035);
        tone(150, 0.075, 0.055, "square", 0.03);
      } else if (kind === "sizzle") {
        const length = Math.floor(audioContext.sampleRate * 0.2);
        const buffer = audioContext.createBuffer(1, length, audioContext.sampleRate);
        const data = buffer.getChannelData(0);
        for (let index = 0; index < length; index += 1) {
          data[index] = (Math.random() * 2 - 1) * (1 - index / length);
        }
        const source = audioContext.createBufferSource();
        const filter = audioContext.createBiquadFilter();
        const volume = audioContext.createGain();
        source.buffer = buffer;
        filter.type = "highpass";
        filter.frequency.value = 1500;
        volume.gain.value = 0.045;
        source.connect(filter).connect(volume).connect(audioContext.destination);
        source.start(now);
      } else if (kind === "season") {
        tone(760, 0, 0.08, "sine", 0.045);
        tone(1080, 0.07, 0.1, "sine", 0.04);
      } else if (kind === "complete") {
        tone(523, 0, 0.13, "triangle", 0.055);
        tone(659, 0.11, 0.14, "triangle", 0.05);
        tone(784, 0.23, 0.22, "triangle", 0.05);
      } else if (kind === "star") {
        tone(1046, 0, 0.1, "sine", 0.035);
        tone(1318, 0.08, 0.1, "sine", 0.03);
        tone(1568, 0.16, 0.16, "sine", 0.03);
      } else if (kind === "wrong") {
        tone(190, 0, 0.13, "sawtooth", 0.025);
      }
    } catch {}
  }

  function feedbackFor(task, status) {
    if (status === "wrong" || status === "timeout") {
      playSound("wrong");
      try {
        navigator.vibrate?.(25);
      } catch {}
      return;
    }
    playSound(task.stageId === "prep" ? "chop" : task.stageId === "heat" ? "sizzle" : task.stageId === "season" ? "season" : "complete");
  }

  function renderToolbar() {
    const level = currentLevel();
    els.gameMuteButton.textContent = state.muted ? "音效：关" : "音效：开";
    els.gameMuteButton.setAttribute("aria-pressed", String(state.muted));
    els.gameBackButton.hidden = state.screen === "lobby";
    els.gameResetButton.hidden = state.screen !== "lobby";
    els.gameModePill.textContent = state.session?.challenge
      ? "挑战模式 · 窗口 -15%"
      : "经典闯关";
    if (state.screen === "lobby") {
      els.gameToolbarSummary.textContent = state.levels.length
        ? `${state.levels.length} 个已审核关卡`
        : "等待关卡数据";
    } else if (level) {
      els.gameToolbarSummary.textContent = `${level.title} · ${level.subtitle}`;
    }
  }

  function renderLobby() {
    if (!state.levels.length) {
      els.gameLevelGrid.innerHTML = `
        <div class="game-empty">
          <strong>关卡暂时没有加载出来</strong>
          <p>请刷新页面重试；菜谱浏览和其他功能不受影响。</p>
        </div>
      `;
      return;
    }
    els.gameLevelGrid.innerHTML = state.levels
      .map((level, index) => {
        const recipe = level.recipe || {};
        const best = engine.getBest(state.progress, level.recipe_id);
        const stars = best.completed
          ? `${"★".repeat(best.bestStars)}${"☆".repeat(3 - best.bestStars)}`
          : "☆☆☆";
        const minutes = Math.max(2, Math.round(Number(level.estimated_seconds || 180) / 60));
        const taskCount = engine.totalTaskCount(level);
        return `
          <article class="game-level-card" style="--level-index:${index}">
            <span class="game-level-card__number">0${index + 1}</span>
            <div class="game-level-card__icon" aria-hidden="true">${escapeHtml(recipe.icon || "🍲")}</div>
            <div class="game-level-card__copy">
              <span class="game-level-card__difficulty">${escapeHtml(level.difficulty)} · ${taskCount} 步 · 约 ${minutes} 分钟</span>
              <h3>${escapeHtml(level.title)} <small>${escapeHtml(level.subtitle)}</small></h3>
              <p>${escapeHtml(recipe.summary || "从真实菜谱拆解的四阶段闯关。")}</p>
              <div class="game-level-card__best">
                <span class="game-level-card__stars" aria-label="${best.bestStars} 星">${stars}</span>
                <span>${
                  best.completed
                    ? `本机最佳 ${best.bestScore} 分 · 已玩 ${best.playCount} 次`
                    : "尚未挑战，首次完成解锁挑战模式"
                }</span>
              </div>
            </div>
            <div class="game-level-card__actions">
              <button
                class="button button--primary"
                type="button"
                data-game-level="${escapeHtml(level.level_key)}"
                data-game-challenge="false"
              >
                ${best.completed ? "再玩一次" : "开始闯关"}
              </button>
              ${
                best.challengeUnlocked
                  ? `<button class="button button--quiet" type="button" data-game-level="${escapeHtml(level.level_key)}" data-game-challenge="true">挑战模式</button>`
                  : ""
              }
            </div>
          </article>
        `;
      })
      .join("");
  }

  function stageTrackMarkup(level, session) {
    const scores = engine.getStageScores(session);
    return level.stages
      .map((stage, index) => {
        const status =
          index < session.stageIndex
            ? "done"
            : index === session.stageIndex
              ? "current"
              : "upcoming";
        return `
          <div class="game-stage-chip is-${status}">
            <span>${String(index + 1).padStart(2, "0")}</span>
            <strong>${escapeHtml(stage.name)}</strong>
            <small>${scores[stage.id]} / ${stage.points}</small>
          </div>
        `;
      })
      .join("");
  }

  function choiceMarkup(view) {
    return `
      <div class="game-choice-grid">
        ${view.options
          .map(
            (option) => `
              <button class="game-choice-card" type="button" data-choice-id="${escapeHtml(option.id)}">
                <span class="game-choice-card__icon" aria-hidden="true">${escapeHtml(option.icon || "🥄")}</span>
                <strong>${escapeHtml(option.label)}</strong>
                ${option.amount ? `<small>${escapeHtml(option.amount)}</small>` : ""}
              </button>
            `,
          )
          .join("")}
      </div>
    `;
  }

  function sortMarkup(view) {
    return `
      <ol class="game-sort-list">
        ${runtime.selectedSort
          .map((id, index) => {
            const item = runtime.sortItems.get(id);
            if (!item) return "";
            const picked = runtime.sortSelectedId === id;
            return `
              <li
                class="game-sort-card${picked ? " is-picked" : ""}"
                draggable="true"
                data-sort-id="${escapeHtml(id)}"
              >
                <span class="game-sort-card__index">${String(index + 1).padStart(2, "0")}</span>
                <button class="game-sort-card__label" type="button" data-sort-pick="${escapeHtml(id)}">
                  <span aria-hidden="true">${escapeHtml(item.icon || "🥄")}</span>
                  ${escapeHtml(item.label)}
                </button>
                <span class="game-sort-card__moves">
                  <button type="button" data-sort-move="-1" data-sort-target="${escapeHtml(id)}" ${index === 0 ? "disabled" : ""} aria-label="上移 ${escapeHtml(item.label)}">↑</button>
                  <button type="button" data-sort-move="1" data-sort-target="${escapeHtml(id)}" ${index === runtime.selectedSort.length - 1 ? "disabled" : ""} aria-label="下移 ${escapeHtml(item.label)}">↓</button>
                </span>
              </li>
            `;
          })
          .join("")}
      </ol>
      <div class="game-sort-footer">
        <span>拖动卡片，或点选两张卡片交换位置。</span>
        <button class="button button--primary" type="button" data-sort-submit>确认顺序</button>
      </div>
    `;
  }

  function holdMarkup(view) {
    return `
      <div class="game-hold-panel">
        <button class="game-hold-button" type="button" data-hold-button>
          <span>${escapeHtml(view.hold_label)}</span>
          <small>按住 ${(Number(view.duration_ms) / 1000).toFixed(1)} 秒</small>
        </button>
        <div class="game-hold-meter" aria-hidden="true">
          <i id="gameHoldFill"></i>
        </div>
        <p>鼠标、手指或空格键都可以按住；松手太早会扣本阶段 20%，可原地重试。</p>
      </div>
    `;
  }

  function timingMarkup(view) {
    const window = view.window;
    const perfectWidth = Math.min(100, (window.perfectMs / window.limitMs) * 100);
    const okayWidth = Math.min(100, (window.okMs / window.limitMs) * 100);
    return `
      <div class="game-timing-panel">
        <div class="game-timing-track" aria-hidden="true">
          <span class="game-timing-zone game-timing-zone--ok" style="width:${okayWidth.toFixed(2)}%"></span>
          <span class="game-timing-zone game-timing-zone--perfect" style="width:${perfectWidth.toFixed(2)}%"></span>
          <i id="gameTimingNeedle"></i>
        </div>
        <div class="game-timing-labels">
          <span>开始</span>
          <strong id="gameTimingValue">0.00 秒</strong>
          <span>${(window.limitMs / 1000).toFixed(2)} 秒</span>
        </div>
        <button class="button button--primary game-timing-action" type="button" data-timing-action>
          ${escapeHtml(view.action_label)}
        </button>
        <p>金色区是完美时机，浅色区是合格时机；超时会扣本阶段 20% 并自动重试。</p>
      </div>
    `;
  }

  function renderTaskBody(view) {
    if (view.kind === "choice") {
      els.gameTaskBody.innerHTML = choiceMarkup(view);
    } else if (view.kind === "sort") {
      els.gameTaskBody.innerHTML = sortMarkup(view);
    } else if (view.kind === "hold") {
      els.gameTaskBody.innerHTML = holdMarkup(view);
    } else if (view.kind === "timing") {
      els.gameTaskBody.innerHTML = timingMarkup(view);
    }
  }

  function renderFeedback() {
    const feedback = state.session?.feedback;
    if (!feedback) {
      els.gameFeedback.className = "game-feedback";
      els.gameFeedback.innerHTML = "";
      return;
    }
    const good = ["correct", "perfect", "ok"].includes(feedback.status);
    els.gameFeedback.className = `game-feedback is-visible ${good ? "is-good" : "is-bad"}`;
    els.gameFeedback.innerHTML = `
      <strong>${escapeHtml(feedback.message)}</strong>
      <p>${escapeHtml(feedback.explanation)}</p>
      ${
        feedback.penalty
          ? `<small>本阶段扣 ${feedback.penalty} 分，可以原地重试。</small>`
          : ""
      }
    `;
  }

  function startTiming(window) {
    stopTiming();
    runtime.timingWindow = window;
    runtime.timingStartedAt = performance.now();
    let lastPaint = 0;
    const tick = (now) => {
      if (!runtime.timingWindow || !state.session || state.screen !== "play") return;
      const elapsed = now - runtime.timingStartedAt;
      const shouldPaint = !reducedMotion() || now - lastPaint >= 90;
      if (shouldPaint) {
        const ratio = Math.min(1, elapsed / window.limitMs);
        const needle = document.getElementById("gameTimingNeedle");
        const value = document.getElementById("gameTimingValue");
        if (needle) needle.style.left = `${(ratio * 100).toFixed(2)}%`;
        if (value) value.textContent = `${(elapsed / 1000).toFixed(2)} 秒`;
        lastPaint = now;
      }
      if (elapsed >= window.limitMs) {
        stopTiming();
        handleSubmission({ elapsedMs: window.limitMs + 1 });
        return;
      }
      runtime.timingRaf = requestAnimationFrame(tick);
    };
    runtime.timingRaf = requestAnimationFrame(tick);
  }

  function renderPlay() {
    const session = state.session;
    const level = session.level;
    const stage = engine.currentStage(session);
    const task = engine.currentTask(session);
    if (!stage || !task) return;
    const view = engine.presentTask(session);
    const scores = engine.getStageScores(session);
    const tasksBefore = level.stages
      .slice(0, session.stageIndex)
      .reduce((total, item) => total + item.tasks.length, 0);
    const total = engine.totalTaskCount(level);
    const step = tasksBefore + session.taskIndex + 1;
    const signature = `${level.level_key}:${session.stageIndex}:${session.taskIndex}:${session.challenge}:${session.seed}`;

    if (signature !== runtime.taskSignature) {
      runtime.taskSignature = signature;
      runtime.sortSelectedId = "";
      runtime.dragSortId = "";
      runtime.selectedSort =
        task.kind === "sort" ? view.items.map((item) => item.id) : [];
      runtime.sortItems = new Map(
        (view.items || []).map((item) => [String(item.id), item]),
      );
    }

    els.gameStageTrack.innerHTML = stageTrackMarkup(level, session);
    els.gameStageName.textContent = stage.name;
    els.gameStepCount.textContent = `第 ${step} / ${total} 步`;
    els.gameStageScore.textContent = `本阶段 ${scores[stage.id]} / ${stage.points} 分`;
    els.gameProgressFill.style.width = `${(((step - 1) / total) * 100).toFixed(1)}%`;
    els.gameKitchen.dataset.stage = stage.id;
    els.gameKitchenFood.textContent = STAGE_FOOD[stage.id] || "🥘";
    els.gameKitchenDish.textContent = level.title;
    els.gameKitchenVariant.textContent = level.subtitle;
    els.gameTaskKicker.textContent = TASK_KICKERS[view.kind] || "动手操作";
    els.gameTaskPrompt.textContent = view.prompt;
    renderTaskBody(view);
    renderFeedback();

    const fullTask = engine.currentTask(session);
    fullTask.stageId = stage.id;
    if (view.kind === "timing") {
      startTiming(view.window);
    } else {
      stopTiming();
    }
  }

  function renderResult() {
    const session = state.session;
    const level = session.level;
    const result = session.result;
    const best = engine.getBest(state.progress, level.recipe_id);
    els.gameResultDish.textContent = `${level.title} · ${level.subtitle}`;
    els.gameResultStars.textContent = `${"★".repeat(result.stars)}${"☆".repeat(3 - result.stars)}`;
    els.gameResultStars.setAttribute("aria-label", `${result.stars} 星`);
    els.gameResultTotal.textContent = `${result.total} 分`;
    els.gameResultBest.textContent = `本机最佳 ${best.bestScore} 分 · ${best.bestStars} 星 · 已玩 ${best.playCount} 次`;
    els.gameScoreGrid.innerHTML = level.stages
      .map((stage) => {
        const score = result.stageScores[stage.id];
        const percentage = Math.max(0, Math.min(100, (score / stage.points) * 100));
        return `
          <div class="game-score-row">
            <span>${escapeHtml(stage.name)}</span>
            <strong>${score} / ${stage.points}</strong>
            <i><b style="width:${percentage.toFixed(1)}%"></b></i>
          </div>
        `;
      })
      .join("");
    els.gameResultAdvice.textContent =
      result.improvement ||
      "四个阶段都很稳。现在可以试试挑战模式：卡片会打乱、用量会隐藏，时机窗口再缩短 15%。";
    const index = state.levels.findIndex(
      (item) => item.level_key === level.level_key,
    );
    const next = state.levels[index + 1] || null;
    els.gameNextButton.textContent = next ? `下一道菜 · ${next.title}` : "回到关卡大厅";
    els.gameChallengeButton.hidden =
      !best.challengeUnlocked || session.challenge;
  }

  function render() {
    if (!ready) return;
    renderToolbar();
    els.gameLoading.hidden = true;
    els.gameLobby.hidden = state.screen !== "lobby";
    els.gamePlay.hidden = state.screen !== "play";
    els.gameResult.hidden = state.screen !== "result";
    if (state.screen === "lobby") renderLobby();
    if (state.screen === "play") renderPlay();
    if (state.screen === "result") renderResult();
  }

  function launch(levelKey, options = {}) {
    if (!ready) return false;
    const level = state.levelByKey.get(String(levelKey));
    if (!level) return false;
    stopLoops();
    resetTaskUi();
    const challenge = Boolean(options.challenge);
    state.session = engine.createSession(level, {
      challenge,
      seed: challenge ? Math.floor(Math.random() * 1_000_000_000) + 1 : 0,
    });
    state.screen = "play";
    render();
    return true;
  }

  function enter() {
    if (!ready) return;
    render();
  }

  function backToLobby() {
    stopLoops();
    state.session = null;
    state.screen = "lobby";
    resetTaskUi();
    render();
  }

  function handleSubmission(response) {
    if (!state.session || state.session.completed) return;
    const stage = engine.currentStage(state.session);
    const task = {...engine.currentTask(state.session), stageId: stage.id};
    const next = engine.submitTask(state.session, response);
    state.session = next;
    feedbackFor(task, next.feedback?.status);
    if (next.completed) {
      state.progress = engine.updateProgress(
        state.progress,
        next.level,
        next.result,
      );
      saveProgress();
      state.screen = "result";
      stopLoops();
      playSound("complete");
      root.setTimeout(() => playSound("star"), 260);
      render();
      return;
    }
    render();
  }

  function moveSortItem(id, direction) {
    const from = runtime.selectedSort.indexOf(id);
    const to = from + direction;
    if (from < 0 || to < 0 || to >= runtime.selectedSort.length) return;
    [runtime.selectedSort[from], runtime.selectedSort[to]] = [
      runtime.selectedSort[to],
      runtime.selectedSort[from],
    ];
    renderPlay();
  }

  function pickSortItem(id) {
    if (!runtime.sortSelectedId) {
      runtime.sortSelectedId = id;
      renderPlay();
      return;
    }
    if (runtime.sortSelectedId === id) {
      runtime.sortSelectedId = "";
      renderPlay();
      return;
    }
    const first = runtime.selectedSort.indexOf(runtime.sortSelectedId);
    const second = runtime.selectedSort.indexOf(id);
    if (first >= 0 && second >= 0) {
      [runtime.selectedSort[first], runtime.selectedSort[second]] = [
        runtime.selectedSort[second],
        runtime.selectedSort[first],
      ];
    }
    runtime.sortSelectedId = "";
    renderPlay();
  }

  function startHold() {
    if (
      runtime.holdActive ||
      !state.session ||
      state.screen !== "play" ||
      engine.currentTask(state.session)?.kind !== "hold"
    ) {
      return;
    }
    const view = engine.presentTask(state.session);
    runtime.holdActive = true;
    runtime.holdDuration = Number(view.duration_ms || 0);
    runtime.holdStartedAt = performance.now();
    const button = els.gameTaskBody.querySelector("[data-hold-button]");
    button?.classList.add("is-holding");
    const fill = document.getElementById("gameHoldFill");
    const tick = (now) => {
      if (!runtime.holdActive) return;
      const ratio = Math.min(1, (now - runtime.holdStartedAt) / runtime.holdDuration);
      if (fill) fill.style.width = `${(ratio * 100).toFixed(1)}%`;
      if (ratio >= 1) {
        runtime.holdActive = false;
        runtime.holdRaf = 0;
        handleSubmission({ heldMs: runtime.holdDuration });
        return;
      }
      runtime.holdRaf = requestAnimationFrame(tick);
    };
    runtime.holdRaf = requestAnimationFrame(tick);
  }

  function finishHold() {
    if (!runtime.holdActive) return;
    runtime.holdActive = false;
    if (runtime.holdRaf) cancelAnimationFrame(runtime.holdRaf);
    runtime.holdRaf = 0;
    const heldMs = performance.now() - runtime.holdStartedAt;
    handleSubmission({ heldMs });
  }

  function bindEvents() {
    if (eventsBound) return;
    eventsBound = true;

    els.gameBackButton.addEventListener("click", backToLobby);
    els.gameResultLobbyButton.addEventListener("click", backToLobby);

    els.gameMuteButton.addEventListener("click", () => {
      state.muted = !state.muted;
      saveMuted();
      renderToolbar();
    });

    els.gameResetButton.addEventListener("click", () => {
      if (!root.confirm("确定清除这台设备上的关卡最佳成绩和挑战解锁进度吗？")) {
        return;
      }
      state.progress = engine.resetProgress();
      saveProgress();
      renderLobby();
    });

    els.gameLevelGrid.addEventListener("click", (event) => {
      const button = event.target.closest("[data-game-level]");
      if (!button) return;
      launch(button.dataset.gameLevel, {
        challenge: button.dataset.gameChallenge === "true",
      });
    });

    els.gameRetryButton.addEventListener("click", () => {
      const level = currentLevel();
      if (level) launch(level.level_key, { challenge: state.session.challenge });
    });

    els.gameChallengeButton.addEventListener("click", () => {
      const level = currentLevel();
      if (level) launch(level.level_key, { challenge: true });
    });

    els.gameNextButton.addEventListener("click", () => {
      const level = currentLevel();
      if (!level) return backToLobby();
      const index = state.levels.findIndex(
        (item) => item.level_key === level.level_key,
      );
      const next = state.levels[index + 1];
      if (next) launch(next.level_key, { challenge: false });
      else backToLobby();
    });

    els.gameTaskBody.addEventListener("click", (event) => {
      const choice = event.target.closest("[data-choice-id]");
      if (choice) {
        handleSubmission({ optionId: choice.dataset.choiceId });
        return;
      }
      const timingAction = event.target.closest("[data-timing-action]");
      if (timingAction && runtime.timingStartedAt) {
        const elapsedMs = performance.now() - runtime.timingStartedAt;
        stopTiming();
        handleSubmission({ elapsedMs });
        return;
      }
      const move = event.target.closest("[data-sort-move]");
      if (move) {
        moveSortItem(move.dataset.sortTarget, Number(move.dataset.sortMove));
        return;
      }
      const pick = event.target.closest("[data-sort-pick]");
      if (pick) {
        pickSortItem(pick.dataset.sortPick);
        return;
      }
      if (event.target.closest("[data-sort-submit]")) {
        handleSubmission({ order: runtime.selectedSort.slice() });
      }
    });

    els.gameTaskBody.addEventListener("pointerdown", (event) => {
      const button = event.target.closest("[data-hold-button]");
      if (!button) return;
      event.preventDefault();
      try {
        button.setPointerCapture(event.pointerId);
      } catch {}
      startHold();
    });
    els.gameTaskBody.addEventListener("pointerup", (event) => {
      if (event.target.closest("[data-hold-button]")) finishHold();
    });
    els.gameTaskBody.addEventListener("pointercancel", finishHold);

    els.gameTaskBody.addEventListener("keydown", (event) => {
      const button = event.target.closest("[data-hold-button]");
      if (!button || ![" ", "Enter"].includes(event.key) || event.repeat) return;
      event.preventDefault();
      startHold();
    });
    els.gameTaskBody.addEventListener("keyup", (event) => {
      const button = event.target.closest("[data-hold-button]");
      if (!button || ![" ", "Enter"].includes(event.key)) return;
      event.preventDefault();
      finishHold();
    });
    els.gameTaskBody.addEventListener("blur", finishHold, true);

    els.gameTaskBody.addEventListener("dragstart", (event) => {
      const card = event.target.closest("[data-sort-id]");
      if (!card) return;
      runtime.dragSortId = card.dataset.sortId;
      card.classList.add("is-dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", runtime.dragSortId);
    });
    els.gameTaskBody.addEventListener("dragover", (event) => {
      const card = event.target.closest("[data-sort-id]");
      if (!card || !runtime.dragSortId) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      els.gameTaskBody
        .querySelectorAll(".is-drop-target")
        .forEach((node) => node.classList.remove("is-drop-target"));
      card.classList.add("is-drop-target");
    });
    els.gameTaskBody.addEventListener("drop", (event) => {
      const card = event.target.closest("[data-sort-id]");
      if (!card || !runtime.dragSortId) return;
      event.preventDefault();
      const from = runtime.selectedSort.indexOf(runtime.dragSortId);
      const to = runtime.selectedSort.indexOf(card.dataset.sortId);
      if (from >= 0 && to >= 0 && from !== to) {
        const [moved] = runtime.selectedSort.splice(from, 1);
        runtime.selectedSort.splice(to, 0, moved);
      }
      runtime.dragSortId = "";
      runtime.sortSelectedId = "";
      renderPlay();
    });
    els.gameTaskBody.addEventListener("dragend", () => {
      runtime.dragSortId = "";
    });
  }

  root.XmetaiGameUI = {
    init,
    setLevels,
    launch,
    enter,
    leave,
    isReady: () => ready,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
