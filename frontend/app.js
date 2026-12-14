const configuredApiBase =
  typeof window.XMETA_FOOD_API_BASE === "string"
    ? window.XMETA_FOOD_API_BASE.replace(/\/$/, "")
    : "";
const isLocalPreview = ["127.0.0.1", "localhost"].includes(
  window.location.hostname,
);
const API_BASE =
  configuredApiBase ||
  (isLocalPreview && window.location.port
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : "");
const { geometryToPath, groupRecipesForMap, precisionLabel } =
  window.XmetaiMapModel || {};

const SESSION_ID = (() => {
  const key = "xmetai-food-session";
  let value = localStorage.getItem(key);
  if (!value) {
    value =
      window.crypto?.randomUUID?.() ||
      `session-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    localStorage.setItem(key, value);
  }
  return value;
})();

const PROMPTS = [
  "冰箱有鸡蛋和番茄，15分钟能做什么？",
  "两个人吃，想减脂，推荐几道快手菜",
  "鸡胸肉、西兰花和蘑菇能做点什么？",
  "今晚想吃一道下饭的川菜",
];

const CARD_COLORS = [
  "#e2ebe0",
  "#f2dfd1",
  "#e9e2c9",
  "#dce7eb",
  "#eadfd8",
  "#e1e6cf",
  "#e5dce9",
  "#f0e4cc",
];

const VALID_VIEWS = new Set(["home", "recipes", "map", "assistant", "game"]);
const VIEW_TITLES = {
  home: "灶见 · AI 菜谱工作台",
  recipes: "全部菜谱 · 灶见",
  map: "风味地图 · 灶见",
  assistant: "AI 助手 · 灶见",
  game: "做菜小游戏 · 灶见",
};

const state = {
  recipes: [],
  filteredRecipes: [],
  stats: null,
  health: null,
  query: "",
  activeTag: "",
  activeView: "home",
  isChatting: false,
  hasBootstrapped: false,
  historyLoaded: false,
  runtimeRecipes: new Map(),
  mapMarkers: [],
  selectedMarkerId: "",
  mapView: "china",
  countriesGeoJson: null,
  gameLevels: [],
  pendingGameStart: null,
};

const elements = {
  views: document.querySelectorAll("[data-view]"),
  navLinks: document.querySelectorAll("[data-nav]"),
  apiState: document.querySelector("#apiState"),
  apiStateText: document.querySelector("#apiStateText"),
  chatMessages: document.querySelector("#chatMessages"),
  chatForm: document.querySelector("#chatForm"),
  chatInput: document.querySelector("#chatInput"),
  sendButton: document.querySelector("#sendButton"),
  promptRow: document.querySelector("#promptRow"),
  aiModeBadge: document.querySelector("#aiModeBadge"),
  deepseekState: document.querySelector("#deepseekState"),
  modelName: document.querySelector("#modelName"),
  recipeGrid: document.querySelector("#recipeGrid"),
  recipeEmpty: document.querySelector("#recipeEmpty"),
  recipeCountLabel: document.querySelector("#recipeCountLabel"),
  recipeSearch: document.querySelector("#recipeSearch"),
  clearSearch: document.querySelector("#clearSearch"),
  tagFilters: document.querySelector("#tagFilters"),
  resetFilters: document.querySelector("#resetFilters"),
  recipeDialog: document.querySelector("#recipeDialog"),
  recipeDetail: document.querySelector("#recipeDetail"),
  dialogClose: document.querySelector("#dialogClose"),
  mapMarkers: document.querySelector("#mapMarkers"),
  mapCountries: document.querySelector("#mapCountries"),
  mapCanvas: document.querySelector("#mapCanvas"),
  mapDishList: document.querySelector("#mapDishList"),
  mapPanelTitle: document.querySelector("#mapPanelTitle"),
  mapStage: document.querySelector("#mapStage"),
  mapSummary: document.querySelector("#mapSummary"),
  mapViewSwitch: document.querySelector(".map-view-switch"),
  mapRegionKicker: document.querySelector("#mapRegionKicker"),
  mapRegionTitle: document.querySelector("#mapRegionTitle"),
  mapRegionNote: document.querySelector("#mapRegionNote"),
  toast: document.querySelector("#toast"),
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function normalize(value) {
  return String(value ?? "").trim().toLowerCase();
}

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("服务返回了无法识别的内容");
  }

  if (!response.ok) {
    throw new Error(payload?.error || `请求失败（${response.status}）`);
  }
  return payload;
}

function setApiStatus(status, text) {
  elements.apiState.classList.remove("is-online", "is-offline");
  elements.apiState.classList.add(`is-${status}`);
  elements.apiStateText.textContent = text;
}

function setAiBadge(kind, text) {
  elements.aiModeBadge.classList.remove("is-local", "is-ai");
  elements.aiModeBadge.classList.add(kind === "ai" ? "is-ai" : "is-local");
  elements.aiModeBadge.innerHTML = `<i aria-hidden="true"></i>${escapeHtml(text)}`;
}

function applyHealth(health) {
  state.health = health;
  const ai = health?.ai || {};
  const configured = Boolean(ai.configured);
  setApiStatus("online", configured ? "DeepSeek 已连接" : "本地菜谱模式");
  setAiBadge(configured ? "ai" : "local", configured ? "DeepSeek 在线" : "本地模式");
  elements.deepseekState.textContent = configured ? "已配置" : "本地兜底";
  elements.modelName.textContent = configured
    ? `DeepSeek · ${ai.model || "chat"}`
    : "本地菜谱引擎";
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("is-visible");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => {
    elements.toast.classList.remove("is-visible");
  }, 2600);
}

function formatDifficulty(value) {
  return value || "简单";
}

function currentView() {
  const view = window.location.hash.replace("#", "");
  return VALID_VIEWS.has(view) ? view : "home";
}

function applyView({ scroll = true } = {}) {
  const view = currentView();
  state.activeView = view;
  elements.views.forEach((section) => {
    const isActive = section.dataset.view === view;
    section.classList.toggle("is-active", isActive);
    section.hidden = !isActive;
  });
  elements.navLinks.forEach((link) => {
    const isActive = link.dataset.nav === view;
    link.classList.toggle("is-active", isActive);
    if (isActive) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  });
  document.title = VIEW_TITLES[view];
  if (scroll) window.scrollTo({ top: 0, behavior: "auto" });
  if (view === "assistant") {
    loadChatHistory();
  }
  if (view === "map") {
    renderMap();
  }
  if (view === "game") {
    if (window.XmetaiGameUI?.isReady?.()) {
      if (!consumePendingGameStart()) {
        window.XmetaiGameUI.enter();
      }
    }
  } else {
    window.XmetaiGameUI?.leave?.();
  }
}

function consumePendingGameStart() {
  const pending = state.pendingGameStart;
  if (!pending || !window.XmetaiGameUI?.isReady?.()) return false;
  state.pendingGameStart = null;
  return window.XmetaiGameUI.launch(pending.levelKey, {
    challenge: pending.challenge,
  });
}

function launchGameLevel(levelKey, options = {}) {
  state.pendingGameStart = {
    levelKey,
    challenge: Boolean(options.challenge),
  };
  closeRecipe();
  if (currentView() === "game" && window.XmetaiGameUI?.isReady?.()) {
    consumePendingGameStart();
  } else {
    window.location.hash = "#game";
  }
}

function renderStats() {
  if (!state.stats) return;
  document.querySelectorAll("[data-stat]").forEach((node) => {
    const key = node.dataset.stat;
    node.textContent = new Intl.NumberFormat("zh-CN").format(
      state.stats[key] ?? 0,
    );
  });
}

function renderPrompts() {
  elements.promptRow.innerHTML = PROMPTS.map(
    (prompt) =>
      `<button class="prompt-chip" type="button" data-prompt="${escapeHtml(prompt)}">${escapeHtml(
        prompt,
      )}</button>`,
  ).join("");
}

function renderTagFilters() {
  const tags = Object.entries(state.stats?.tags || {})
    .slice(0, 10)
    .map(([tag]) => tag);

  elements.tagFilters.innerHTML = [
    `<button class="filter-chip" type="button" data-tag="" aria-pressed="${
      state.activeTag === "" ? "true" : "false"
    }">全部</button>`,
    ...tags.map(
      (tag) =>
        `<button class="filter-chip" type="button" data-tag="${escapeHtml(
          tag,
        )}" aria-pressed="${state.activeTag === tag ? "true" : "false"}">${escapeHtml(
          tag,
        )}</button>`,
    ),
  ].join("");
}

function matchesSearch(recipe, query) {
  if (!query) return true;
  const haystack = [
    recipe.name,
    ...(recipe.aliases || []),
    ...(recipe.ingredients || []).map((item) => item.name),
    ...(recipe.tags || []),
    ...(recipe.variants || []).map((variant) => variant.variant_name),
    recipe.location?.province,
    recipe.location?.city,
    recipe.cuisine,
  ]
    .join(" ")
    .toLowerCase();

  if (haystack.includes(query)) return true;
  return Array.from(query).every(
    (character) => !/[\u4e00-\u9fff]/.test(character) || haystack.includes(character),
  );
}

function filterRecipes() {
  const query = normalize(state.query);
  state.filteredRecipes = state.recipes.filter(
    (recipe) =>
      matchesSearch(recipe, query) &&
      (!state.activeTag || recipe.tags?.includes(state.activeTag)),
  );
  renderRecipeGrid();
}

function recipeCard(recipe, index) {
  const accent = CARD_COLORS[index % CARD_COLORS.length];
  const tags = (recipe.tags || [])
    .slice(0, 2)
    .map((tag) => `<span>${escapeHtml(tag)}</span>`)
    .join("");
  const locationLabel = recipe.location?.city
    ? `<span>${escapeHtml(recipe.location.city)}</span>`
    : "";
  const variantLabel =
    (recipe.variants?.length || 1) > 1
      ? `<span>${recipe.variants.length} 种做法</span>`
      : "";

  return `
    <button
      class="recipe-card"
      type="button"
      data-recipe-id="${escapeHtml(recipe.id)}"
      style="--card-accent:${accent}; animation-delay:${Math.min(index * 35, 280)}ms"
      aria-label="查看${escapeHtml(recipe.name)}的完整教程"
    >
      <span class="recipe-card__visual" aria-hidden="true">
        <span>${escapeHtml(recipe.icon || "🍲")}</span>
      </span>
      <span class="recipe-card__content">
        <span class="recipe-card__meta">
          <span>${escapeHtml(recipe.cuisine)}</span>
          <span>${escapeHtml(formatDifficulty(recipe.difficulty))}</span>
          ${locationLabel}
          ${variantLabel}
        </span>
        <h3>${escapeHtml(recipe.name)}</h3>
        <p>${escapeHtml(recipe.summary || "一份可以照着做的家常菜谱。")}</p>
        <span class="recipe-card__tags">${tags}</span>
      </span>
      <span class="recipe-card__arrow" aria-hidden="true">↗</span>
    </button>
  `;
}

function renderRecipeGrid() {
  elements.recipeGrid.setAttribute("aria-busy", "false");
  elements.recipeGrid.innerHTML = state.filteredRecipes
    .map(recipeCard)
    .join("");
  elements.recipeGrid.hidden = state.filteredRecipes.length === 0;
  elements.recipeEmpty.hidden = state.filteredRecipes.length !== 0;
  const variantCount = state.filteredRecipes.reduce(
    (total, recipe) => total + (recipe.variants?.length || 1),
    0,
  );
  elements.recipeCountLabel.textContent = `共 ${state.filteredRecipes.length} 道菜品 · ${variantCount} 种做法`;
  elements.clearSearch.hidden = !state.query;
}

function applyMapViewChrome() {
  const isWorld = state.mapView === "world";
  elements.mapPanelTitle.textContent = isWorld
    ? "世界风味坐标"
    : "中国家常味觉分布";
  elements.mapStage.setAttribute(
    "aria-label",
    isWorld ? "世界风味地图选菜" : "中国风味地图选菜",
  );
  elements.mapCanvas.setAttribute(
    "aria-label",
    isWorld ? "可交互的世界风味地图" : "可交互的中国风味地图",
  );
  elements.mapCanvas.dataset.view = state.mapView;
  elements.mapViewSwitch
    ?.querySelectorAll("[data-map-view]")
    .forEach((button) => {
      const isActive = button.dataset.mapView === state.mapView;
      button.classList.toggle("is-active", isActive);
      button.setAttribute("aria-pressed", String(isActive));
    });
}

function renderMapCountries() {
  if (!state.countriesGeoJson || typeof geometryToPath !== "function") return;
  const features = state.countriesGeoJson.features || [];
  elements.mapCountries.innerHTML = features
    .map((feature) => {
      const path = geometryToPath(feature.geometry, { view: state.mapView });
      if (!path) return "";
      const properties = feature.properties || {};
      const isChina = ["CHN", "TWN"].includes(properties.ISO_A3);
      return `<path class="map-country${isChina ? " is-china" : ""}" d="${path}"></path>`;
    })
    .join("");
}

function setMapView(view) {
  const nextView = view === "world" ? "world" : "china";
  if (state.mapView === nextView) return;
  state.mapView = nextView;
  state.selectedMarkerId = "";
  applyMapViewChrome();
  renderMapCountries();
  renderMap();
}

function mapMarkerMarkup(marker) {
  const isSelected = marker.id === state.selectedMarkerId;
  const radius = Math.min(19, Math.max(12, 9 + marker.recipes.length * 0.65));
  const labelWidth = Math.min(180, Math.max(58, 26 + marker.label.length * 15));
  return `
    <g
      class="map-marker is-${escapeHtml(marker.precision)}${isSelected ? " is-selected" : ""}"
      data-marker-id="${escapeHtml(marker.id)}"
      role="button"
      tabindex="0"
      aria-label="${escapeHtml(`${marker.label}，${marker.recipes.length} 道菜`)}"
      aria-pressed="${isSelected ? "true" : "false"}"
      transform="translate(${marker.x.toFixed(2)} ${marker.y.toFixed(2)})"
    >
      <title>${escapeHtml(`${marker.label} · ${marker.recipes.length} 道菜`)}</title>
      <circle class="map-marker__pulse" r="${(radius + 7).toFixed(1)}"></circle>
      <circle class="map-marker__dot" r="${radius.toFixed(1)}"></circle>
      <text class="map-marker__count" text-anchor="middle" dy="3.5">${marker.recipes.length}</text>
      <g class="map-marker__label" transform="translate(0 ${(-radius - 21).toFixed(1)})">
        <rect x="${(-labelWidth / 2).toFixed(1)}" y="-12" width="${labelWidth}" height="24" rx="8"></rect>
        <text text-anchor="middle" dy="4">${escapeHtml(marker.label)}</text>
      </g>
    </g>
  `;
}

function mapDishCard(recipe) {
  const variantCount = recipe.variants?.length || 1;
  const location = recipe.location || {};
  const locationLabel = [
    state.mapView === "world" ? location.country : "",
    location.city || location.province,
  ]
    .filter((value, index, values) => value && values.indexOf(value) === index)
    .join(" · ");
  return `
    <button class="map-dish-card" type="button" data-recipe-id="${escapeHtml(recipe.id)}">
      <span class="map-dish-card__icon" aria-hidden="true">${escapeHtml(recipe.icon || "🍲")}</span>
      <span class="map-dish-card__copy">
        <small>${escapeHtml(recipe.cuisine || "家常菜")} · ${escapeHtml(locationLabel || "风味归档")}</small>
        <strong>${escapeHtml(recipe.name)}</strong>
        <span>${escapeHtml(variantCount > 1 ? `${variantCount} 种认可做法` : recipe.variant_name || "经典做法")} · ${escapeHtml(recipe.time_minutes)} 分钟</span>
      </span>
      <span class="map-dish-card__arrow" aria-hidden="true">↗</span>
    </button>
  `;
}

function renderMapSelection() {
  const marker = state.mapMarkers.find(
    (item) => item.id === state.selectedMarkerId,
  );
  if (!marker) {
    elements.mapRegionKicker.textContent = "暂无地域数据";
    elements.mapRegionTitle.textContent = "还没有可展示的菜品";
    elements.mapRegionNote.textContent = "菜谱补充地域信息后，会自动出现在这里。";
    elements.mapDishList.innerHTML =
      '<div class="map-empty">菜谱库暂时没有已审核的地域坐标。</div>';
    return;
  }

  const regionText =
    marker.precision === "national"
      ? marker.province
      : [
          state.mapView === "world" ? marker.country : "",
          marker.province,
          marker.city,
        ]
          .filter((value, index, array) => value && array.indexOf(value) === index)
          .join(" · ");
  elements.mapRegionKicker.textContent = `${precisionLabel(marker.precision)} · ${marker.recipes.length} 道菜`;
  elements.mapRegionTitle.textContent = marker.label;
  elements.mapRegionNote.textContent =
    marker.note ||
    `${regionText}是这道风味在菜谱库中的展示地域，具体做法会继续由 AI 与人工共同复核。`;
  elements.mapDishList.innerHTML = marker.recipes
    .map(mapDishCard)
    .join("");
  elements.mapMarkers.innerHTML = state.mapMarkers
    .map(mapMarkerMarkup)
    .join("");
}

function renderMap() {
  if (!state.recipes.length || typeof groupRecipesForMap !== "function") return;
  const markers = groupRecipesForMap(state.recipes, { view: state.mapView });
  state.mapMarkers = markers;
  if (
    !markers.length ||
    !markers.some((marker) => marker.id === state.selectedMarkerId)
  ) {
    const preferred = [...markers].sort(
      (left, right) => right.recipes.length - left.recipes.length,
    )[0];
    state.selectedMarkerId = preferred?.id || "";
  }
  const visibleRecipeCount = markers.reduce(
    (total, marker) => total + marker.recipes.length,
    0,
  );
  elements.mapSummary.textContent = markers.length
    ? `${markers.length} 个风味坐标 · ${visibleRecipeCount} 道菜品`
    : "等待地域数据";
  elements.mapMarkers.innerHTML = markers.map(mapMarkerMarkup).join("");
  renderMapSelection();
}

function selectMapMarker(markerId) {
  if (!state.mapMarkers.some((marker) => marker.id === markerId)) return;
  state.selectedMarkerId = markerId;
  renderMapSelection();
}

function createMessageRecipeLink(recipe) {
  const button = document.createElement("button");
  button.className = "message-recipe-link";
  button.type = "button";
  button.dataset.recipeId = recipe.id;
  button.innerHTML = `
    <span aria-hidden="true">${escapeHtml(recipe.icon || "🍲")}</span>
    <span>
      <strong>${escapeHtml(recipe.name)}</strong>
      <small>${escapeHtml(recipe.time_minutes)} 分钟 · 查看完整教程</small>
    </span>
    <i aria-hidden="true">›</i>
  `;
  return button;
}

function createSuggestionLinks(suggestions, primaryRecipe) {
  const items = suggestions.filter(
    (item) => item?.id && item.id !== primaryRecipe?.id,
  );
  if (!items.length) return null;

  const wrapper = document.createElement("div");
  wrapper.className = "message-suggestions";
  const label = document.createElement("span");
  label.textContent = "还可以看看";
  wrapper.append(label);

  items.slice(0, 3).forEach((recipe) => {
    state.runtimeRecipes.set(recipe.id, recipe);
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.recipeId = recipe.id;
    button.textContent = `${recipe.icon || "🍲"} ${recipe.name}`;
    wrapper.append(button);
  });
  return wrapper;
}

function addMessage(role, text, { recipe = null, suggestions = [] } = {}) {
  const message = document.createElement("div");
  message.className = `message message--${role}`;

  if (role === "assistant") {
    const avatar = document.createElement("span");
    avatar.className = "message-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "灶";
    message.append(avatar);
  }

  const body = document.createElement("div");
  body.className = "message-body";

  const label = document.createElement("span");
  label.className = "message-label";
  label.textContent = role === "assistant" ? "灶见" : "你";

  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  bubble.textContent = text;

  body.append(label, bubble);

  if (role === "assistant" && recipe) {
    state.runtimeRecipes.set(recipe.id, recipe);
    body.append(createMessageRecipeLink(recipe));
    const suggestionLinks = createSuggestionLinks(suggestions, recipe);
    if (suggestionLinks) body.append(suggestionLinks);
  } else if (role === "assistant") {
    const suggestionLinks = createSuggestionLinks(suggestions, null);
    if (suggestionLinks) body.append(suggestionLinks);
  }

  message.append(body);
  elements.chatMessages.append(message);
  elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
  return message;
}

function addWelcomeMessage() {
  addMessage(
    "assistant",
    "你好，我是灶见。告诉我冰箱里有什么、几个人吃，或者直接报一道想吃的菜，我会从菜谱库里找答案，再把教程理清楚。",
  );
}

async function loadChatHistory() {
  if (state.historyLoaded) return;
  state.historyLoaded = true;
  elements.chatMessages.replaceChildren();

  try {
    const payload = await api(
      `/api/chat/history?session_id=${encodeURIComponent(SESSION_ID)}&limit=40`,
    );
    if (!payload.items?.length) {
      addWelcomeMessage();
      return;
    }
    payload.items.forEach((item) => {
      addMessage(item.role, item.content, { recipe: item.recipe });
    });
  } catch {
    addWelcomeMessage();
  }
}

function addTypingIndicator() {
  const row = document.createElement("div");
  row.className = "message message--assistant";
  row.id = "typingMessage";
  row.innerHTML = `
    <span class="message-avatar" aria-hidden="true">灶</span>
    <span class="message-body">
      <span class="message-label">灶见</span>
      <span class="typing-indicator" aria-label="正在整理菜谱">
        <i></i><i></i><i></i>
      </span>
    </span>
  `;
  elements.chatMessages.append(row);
  elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
}

function removeTypingIndicator() {
  document.querySelector("#typingMessage")?.remove();
}

function setChatBusy(busy) {
  state.isChatting = busy;
  elements.sendButton.disabled = busy;
  elements.chatInput.disabled = busy;
  elements.sendButton.querySelector("span").textContent = busy ? "思考中" : "发送";
}

async function submitChat(rawMessage) {
  const message = rawMessage.trim();
  if (!message || state.isChatting) return;

  addMessage("user", message);
  elements.chatInput.value = "";
  setChatBusy(true);
  addTypingIndicator();

  try {
    const response = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        session_id: SESSION_ID,
        message,
      }),
    });
    removeTypingIndicator();
    addMessage("assistant", response.reply, {
      recipe: response.recipe,
      suggestions: response.suggestions,
    });
    if (response.ai?.status === "used") {
      setApiStatus("online", "DeepSeek 已回复");
      setAiBadge("ai", "DeepSeek 在线");
    } else {
      setAiBadge("local", "本地模式");
    }
  } catch (error) {
    removeTypingIndicator();
    addMessage(
      "assistant",
      `刚才没有连上菜谱服务：${error.message}。请稍后重试。`,
    );
    setApiStatus("offline", "服务未连接");
  } finally {
    setChatBusy(false);
    elements.chatInput.focus();
  }
}

function getRecipeById(recipeId) {
  return (
    state.recipes.find((recipe) => recipe.id === recipeId) ||
    state.runtimeRecipes.get(recipeId) ||
    null
  );
}

function ingredientRows(items = []) {
  return items
    .map(
      (item) => `
        <li>
          <strong>${escapeHtml(item.name)}</strong>
          <span>${escapeHtml(item.amount)}</span>
        </li>
      `,
    )
    .join("");
}

function openRecipe(recipe) {
  if (!recipe) {
    showToast("这份菜谱暂时不在精选库中，可以直接在聊天里继续追问");
    return;
  }

  const wasOpen = elements.recipeDialog.open;
  const previousScrollTop = wasOpen ? elements.recipeDetail.scrollTop : 0;
  const recipeIndex = Math.max(
    0,
    state.recipes.findIndex((item) => item.id === recipe.id),
  );
  const accent = CARD_COLORS[recipeIndex % CARD_COLORS.length];
  const variants = recipe.variants || [];
  const location = recipe.location || {};
  const locationLabel =
    location.province && location.city && location.province !== location.city
      ? `${location.province} · ${location.city}`
      : location.city || location.province;
  const gameLevel = state.gameLevels.find(
    (level) => level.recipe_id === recipe.id,
  );
  const gameButton = gameLevel
    ? `
      <button
        class="button button--primary detail-game-button"
        type="button"
        data-start-game-level="${escapeHtml(gameLevel.level_key)}"
      >
        玩这道菜
        <span>四阶段闯关 · 约 2～4 分钟</span>
      </button>
    `
    : "";
  const variantSwitcher =
    variants.length > 1
      ? `
        <div class="variant-switcher" aria-label="选择这道菜的做法">
          <span class="variant-switcher__label">认可做法</span>
          ${variants
            .map(
              (variant, index) => `
                <button
                  class="variant-tab${variant.id === recipe.id ? " is-active" : ""}"
                  type="button"
                  data-variant-id="${escapeHtml(variant.id)}"
                  aria-pressed="${variant.id === recipe.id ? "true" : "false"}"
                >
                  ${escapeHtml(variant.variant_name)}
                  <small>做法 ${index + 1}</small>
                </button>
              `,
            )
            .join("")}
        </div>
      `
      : "";
  const tips = (recipe.tips || [])
    .map((tip) => `<p>${escapeHtml(tip)}</p>`)
    .join("");
  const sourceLink = recipe.reference_url
    ? `<a href="${escapeHtml(
        recipe.reference_url,
      )}" target="_blank" rel="noreferrer">查看公开检索来源 ↗</a>`
    : "";

  elements.recipeDetail.innerHTML = `
    <div class="detail-hero" style="--detail-accent:${accent}">
      <div class="detail-hero__visual" aria-hidden="true">
        <span class="detail-emoji">${escapeHtml(recipe.icon || "🍲")}</span>
      </div>
      <div class="detail-hero__copy">
        <p class="detail-kicker">${escapeHtml(recipe.cuisine || "家常菜谱")} · ${escapeHtml(
          recipe.source || "灶见精选",
        )}${recipe.variant_name ? ` · ${escapeHtml(recipe.variant_name)}` : ""}</p>
        <h2 id="dialogTitle">${escapeHtml(recipe.name)}</h2>
        <p>${escapeHtml(recipe.summary || "一份结构清楚、可以直接下厨的教程。")}</p>
        <div class="detail-facts">
          <span>⏱ ${escapeHtml(recipe.time_minutes)} 分钟</span>
          <span>♨ ${escapeHtml(recipe.difficulty || "简单")}</span>
          <span>◉ ${escapeHtml(recipe.servings)} 人份</span>
          ${locationLabel ? `<span>◎ ${escapeHtml(locationLabel)}</span>` : ""}
          ${(recipe.tags || [])
            .slice(0, 3)
            .map((tag) => `<span>${escapeHtml(tag)}</span>`)
            .join("")}
        </div>
        ${gameButton}
        ${variantSwitcher}
      </div>
    </div>
    <div class="detail-body">
      <div>
        <section class="detail-section">
          <h3>主食材 <span>INGREDIENTS</span></h3>
          <ul class="ingredient-table">
            ${ingredientRows(recipe.ingredients)}
          </ul>
        </section>
        <section class="detail-section">
          <h3>调味料 <span>SEASONING</span></h3>
          <div class="seasoning-box">
            <ul class="ingredient-table">
              ${ingredientRows(recipe.seasonings)}
            </ul>
          </div>
        </section>
      </div>
      <div>
        <section class="detail-section">
          <h3>开始做菜 <span>METHOD</span></h3>
          <ol class="step-list">
            ${(recipe.steps || [])
              .map((step) => `<li>${escapeHtml(step)}</li>`)
              .join("")}
          </ol>
        </section>
        <section class="detail-section">
          <h3>灶见小贴士 <span>NOTES</span></h3>
          <div class="tips-box">${tips || "<p>按自己的口味调整盐和辣度。</p>"}</div>
          <p class="detail-source">
            ${escapeHtml(recipe.source || "灶见精选")} ${sourceLink}
          </p>
        </section>
      </div>
    </div>
  `;

  if (!wasOpen) {
    elements.recipeDialog.showModal();
    document.body.classList.add("is-dialog-open");
    elements.dialogClose.focus();
  } else {
    elements.recipeDetail.scrollTop = previousScrollTop;
    elements.recipeDetail.querySelector(".variant-tab.is-active")?.focus();
  }
}

function closeRecipe() {
  if (elements.recipeDialog.open) elements.recipeDialog.close();
  document.body.classList.remove("is-dialog-open");
}

function bindEvents() {
  window.addEventListener("hashchange", () => applyView());

  elements.chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    submitChat(elements.chatInput.value);
  });

  elements.chatInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      elements.chatForm.requestSubmit();
    }
  });

  elements.promptRow.addEventListener("click", (event) => {
    const button = event.target.closest("[data-prompt]");
    if (!button) return;
    submitChat(button.dataset.prompt);
  });

  elements.recipeSearch.addEventListener("input", () => {
    state.query = elements.recipeSearch.value;
    filterRecipes();
  });

  elements.clearSearch.addEventListener("click", () => {
    state.query = "";
    elements.recipeSearch.value = "";
    filterRecipes();
    elements.recipeSearch.focus();
  });

  elements.tagFilters.addEventListener("click", (event) => {
    const button = event.target.closest("[data-tag]");
    if (!button) return;
    state.activeTag = button.dataset.tag;
    renderTagFilters();
    filterRecipes();
  });

  elements.resetFilters.addEventListener("click", () => {
    state.query = "";
    state.activeTag = "";
    elements.recipeSearch.value = "";
    renderTagFilters();
    filterRecipes();
  });

  elements.recipeGrid.addEventListener("click", (event) => {
    const card = event.target.closest("[data-recipe-id]");
    if (!card) return;
    openRecipe(getRecipeById(card.dataset.recipeId));
  });

  elements.chatMessages.addEventListener("click", (event) => {
    const link = event.target.closest("[data-recipe-id]");
    if (!link) return;
    openRecipe(getRecipeById(link.dataset.recipeId));
  });

  elements.mapMarkers.addEventListener("click", (event) => {
    const marker = event.target.closest("[data-marker-id]");
    if (!marker) return;
    selectMapMarker(marker.dataset.markerId);
  });

  elements.mapViewSwitch?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-map-view]");
    if (!button) return;
    setMapView(button.dataset.mapView);
  });

  elements.mapMarkers.addEventListener("keydown", (event) => {
    if (!["Enter", " "].includes(event.key)) return;
    const marker = event.target.closest("[data-marker-id]");
    if (!marker) return;
    event.preventDefault();
    selectMapMarker(marker.dataset.markerId);
    elements.mapMarkers
      .querySelector(`[data-marker-id="${marker.dataset.markerId}"]`)
      ?.focus();
  });

  elements.mapDishList.addEventListener("click", (event) => {
    const card = event.target.closest("[data-recipe-id]");
    if (!card) return;
    openRecipe(getRecipeById(card.dataset.recipeId));
  });

  elements.recipeDetail.addEventListener("click", async (event) => {
    const startGame = event.target.closest("[data-start-game-level]");
    if (startGame) {
      launchGameLevel(startGame.dataset.startGameLevel, { challenge: false });
      return;
    }
    const variant = event.target.closest("[data-variant-id]");
    if (!variant || variant.dataset.loading === "true") return;
    variant.dataset.loading = "true";
    try {
      const recipe = await api(
        `/api/recipes/${encodeURIComponent(variant.dataset.variantId)}`,
      );
      state.runtimeRecipes.set(recipe.id, recipe);
      openRecipe(recipe);
    } catch (error) {
      variant.dataset.loading = "false";
      showToast(`做法加载失败：${error.message}`);
    }
  });

  elements.dialogClose.addEventListener("click", closeRecipe);
  elements.recipeDialog.addEventListener("click", (event) => {
    if (event.target === elements.recipeDialog) closeRecipe();
  });
  elements.recipeDialog.addEventListener("close", () => {
    document.body.classList.remove("is-dialog-open");
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && elements.recipeDialog.open) {
      closeRecipe();
    }
  });
}

async function bootstrap() {
  if (state.hasBootstrapped) return;
  state.hasBootstrapped = true;
  renderPrompts();
  bindEvents();
  applyMapViewChrome();
  applyView({ scroll: false });

  try {
    const gameLevelsPromise = api("/api/game-levels").catch((error) => {
      console.error(error);
      return { items: [], total: 0 };
    });
    const countriesPromise = fetch("./data/countries.geo.json")
      .then((response) => {
        if (!response.ok) throw new Error("国家边界数据加载失败");
        return response.json();
      })
      .catch((error) => {
        console.error(error);
        return null;
      });
    const [health, stats, recipesPayload, gamePayload, countriesGeoJson] =
      await Promise.all([
        api("/api/health"),
        api("/api/stats"),
        api("/api/recipes"),
        gameLevelsPromise,
        countriesPromise,
      ]);
    applyHealth(health);
    state.stats = stats;
    state.recipes = recipesPayload.items || [];
    state.countriesGeoJson = countriesGeoJson;
    state.gameLevels = gamePayload.items || [];
    state.filteredRecipes = [...state.recipes];
    renderStats();
    renderTagFilters();
    renderRecipeGrid();
    renderMapCountries();
    renderMap();
    window.XmetaiGameUI?.init({ levels: state.gameLevels });
    if (currentView() === "game") {
      applyView({ scroll: false });
    }
  } catch (error) {
    elements.recipeGrid.setAttribute("aria-busy", "false");
    elements.recipeGrid.innerHTML = "";
    elements.recipeEmpty.hidden = false;
    elements.recipeCountLabel.textContent = "菜谱加载失败";
    setApiStatus("offline", "服务未连接");
    setAiBadge("local", "等待服务");
    elements.deepseekState.textContent = "等待服务";
    window.XmetaiGameUI?.init({ levels: [] });
    console.error(error);
  }
}

bootstrap();
