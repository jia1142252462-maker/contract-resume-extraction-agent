const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const state = {
  documentType: "auto",
  samples: [],
  health: null,
  stats: null,
  result: null,
  busy: false,
  loadingTimer: null,
  activeView: "workspace",
  history: [],
  batchItems: [],
};

const HISTORY_KEY = "wenxi_extraction_history_v1";

function escapeHtml(value = "") {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  let payload = null;
  if (response.headers.get("content-type")?.includes("application/json")) {
    payload = await response.json();
  }
  if (!response.ok) {
    throw new Error(payload?.detail || `请求失败（${response.status}）`);
  }
  return response.status === 204 ? null : payload;
}

function toast(message, type = "success") {
  const node = document.createElement("div");
  node.className = `toast ${type === "error" ? "error" : ""}`;
  node.innerHTML = `
    <svg viewBox="0 0 24 24">${
      type === "error"
        ? '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 17h0"/>'
        : '<circle cx="12" cy="12" r="9"/><path d="m7 12 3 3 7-8"/>'
    }</svg><span>${escapeHtml(message)}</span>`;
  $("#toast-stack").append(node);
  setTimeout(() => node.remove(), 3600);
}

async function initialize() {
  bindEvents();
  loadHistory();
  const [health, stats, samples] = await Promise.allSettled([
    api("/api/health"),
    api("/api/stats"),
    api("/api/samples"),
  ]);
  if (health.status === "fulfilled") updateHealth(health.value);
  else markOffline();
  if (stats.status === "fulfilled") updateStats(stats.value);
  if (samples.status === "fulfilled") state.samples = samples.value;
}

function bindEvents() {
  $$(".nav-item").forEach((button) => {
    button.addEventListener("click", () => switchView(button.dataset.view));
  });
  $("#menu-btn").addEventListener("click", () => toggleMenu(true));
  $("#mobile-scrim").addEventListener("click", () => toggleMenu(false));
  $("#api-docs-btn").addEventListener("click", () => window.open("/api/docs", "_blank"));
  $("#new-task-btn").addEventListener("click", resetTask);
  $("#api-docs-btn").addEventListener("click", () => window.open("/api/docs", "_blank"));

  $$("#type-switch button").forEach((button) => {
    button.addEventListener("click", () => setDocumentType(button.dataset.type));
  });
  $$("[data-sample]").forEach((button) => {
    button.addEventListener("click", () => loadSample(button.dataset.sample));
  });
  $("#document-input").addEventListener("input", updateEditor);
  $("#run-btn").addEventListener("click", runExtraction);
  $("#upload-trigger").addEventListener("click", () => $("#file-input").click());
  $("#file-input").addEventListener("change", (event) => {
    const files = [...event.target.files];
    if (files.length) processFiles(files);
    event.target.value = "";
  });

  const dropZone = $("#drop-zone");
  ["dragenter", "dragover"].forEach((name) => {
    dropZone.addEventListener(name, (event) => {
      event.preventDefault();
      dropZone.classList.add("dragging");
    });
  });
  ["dragleave", "drop"].forEach((name) => {
    dropZone.addEventListener(name, (event) => {
      event.preventDefault();
      dropZone.classList.remove("dragging");
    });
  });
  dropZone.addEventListener("drop", (event) => {
    const files = [...event.dataTransfer.files];
    if (files.length) processFiles(files);
  });

  $$(".result-tabs button").forEach((button) => {
    button.addEventListener("click", () => switchResultTab(button.dataset.resultTab));
  });
  $("#copy-json-btn").addEventListener("click", copyJson);
  $("#download-json-btn").addEventListener("click", downloadJson);
  $("#clear-history-btn").addEventListener("click", clearHistory);
  $("#recent-list").addEventListener("click", restoreHistoryItem);
  $("#review-btn").addEventListener("click", openReview);
  $("#review-close-btn").addEventListener("click", () => $("#review-dialog").close());
  $("#review-cancel-btn").addEventListener("click", () => $("#review-dialog").close());
  $("#review-save-btn").addEventListener("click", saveReview);
  $("#review-dialog").addEventListener("click", (event) => {
    if (event.target === $("#review-dialog")) $("#review-dialog").close();
  });
  $("#batch-tray").addEventListener("click", handleBatchClick);
}

function updateHealth(health) {
  state.health = health;
  const modeNames = {
    demo: "离线演示引擎",
    ollama: health.decoder,
    outlines: health.decoder,
  };
  $("#engine-name").textContent = modeNames[health.mode] || health.mode;
  $("#engine-detail").textContent =
    health.mode === "demo"
      ? "完整状态机与校验，不下载模型"
      : health.decoder;
  $("#threshold-value").textContent = `${Math.round(health.confidence_threshold * 100)}%`;
  $("#retry-value").textContent = `${health.max_repair_attempts} 次`;
}

function updateStats(stats) {
  state.stats = stats;
  $("#stat-count").textContent = Number(stats.extractions || 0);
  $("#stat-format").textContent = stats.extractions
    ? `${Math.round(stats.format_pass_rate * 100)}%`
    : "—";
  $("#stat-latency").textContent = stats.extractions
    ? `${Number(stats.avg_latency_ms).toFixed(0)}ms`
    : "—";
}

async function refreshStats() {
  try {
    updateStats(await api("/api/stats"));
  } catch {
    // A stats refresh failure must not hide a completed extraction result.
  }
}

function markOffline() {
  const chip = $("#health-chip");
  chip.classList.add("error");
  $("span", chip).textContent = "服务不可用";
  $("#engine-name").textContent = "无法连接服务";
  $(".engine-head i").classList.add("error");
}

function toggleMenu(open) {
  $("#sidebar").classList.toggle("open", open);
  $("#mobile-scrim").classList.toggle("open", open);
}

function switchView(view) {
  if (!["workspace", "schemas"].includes(view)) return;
  state.activeView = view;
  $$(".view").forEach((section) => section.classList.toggle("active", section.id === `${view}-view`));
  $$(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  $("#page-title").textContent = view === "workspace" ? "信息抽取" : "Schema 实验室";
  toggleMenu(false);
}

function setDocumentType(type) {
  state.documentType = type;
  $$("#type-switch button").forEach((button) => {
    button.classList.toggle("active", button.dataset.type === type);
  });
}

function loadSample(id) {
  const sample = state.samples.find((item) => item.id === id);
  if (!sample) {
    toast("示例尚未加载完成", "error");
    return;
  }
  $("#document-input").value = sample.text;
  setDocumentType(sample.document_type);
  updateEditor();
  $("#document-input").focus();
  toast(`已载入${sample.document_type === "contract" ? "合同" : "简历"}示例`);
}

function updateEditor() {
  const input = $("#document-input");
  $("#char-count").textContent = Number(input.value.length).toLocaleString("zh-CN");
  $("#editor-watermark").classList.toggle("hidden", input.value.length > 0);
}

function resetTask() {
  if (state.busy) return;
  $("#document-input").value = "";
  setDocumentType("auto");
  $("#max-repairs").value = "2";
  updateEditor();
  state.result = null;
  state.batchItems = [];
  $("#result-empty").hidden = false;
  $("#result-content").hidden = true;
  $("#result-loading").hidden = true;
  $("#result-tools").hidden = true;
  $("#batch-tray").hidden = true;
  switchView("workspace");
  $("#document-input").focus();
}

async function runExtraction() {
  const text = $("#document-input").value.trim();
  if (!text) {
    toast("请先输入或上传一份文档", "error");
    $("#document-input").focus();
    return;
  }
  if (state.busy) return;
  setBusy(true);
  showLoading();
  try {
    const result = await api("/api/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        document_type: state.documentType,
        max_repairs: Number($("#max-repairs").value),
        confidence_threshold: Number($("#confidence-threshold").value),
      }),
    });
    renderResult(result);
    addHistory(result);
    refreshStats();
  } catch (error) {
    showFailure(error.message);
    toast(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function extractFile(file) {
  const form = new FormData();
  form.append("file", file);
  const params = new URLSearchParams({
    document_type: state.documentType,
    max_repairs: $("#max-repairs").value,
    confidence_threshold: $("#confidence-threshold").value,
  });
  return api(`/api/extract/file?${params}`, {
    method: "POST",
    body: form,
  });
}

async function processFiles(files) {
  if (state.busy) return;
  setBusy(true);
  state.batchItems = files.map((file) => ({
    filename: file.name,
    status: "pending",
    result: null,
    error: null,
  }));
  renderBatchTray();
  let firstCompleted = true;
  for (let index = 0; index < files.length; index += 1) {
    state.batchItems[index].status = "processing";
    renderBatchTray();
    showLoading();
    $("#loading-title").textContent = `正在处理 ${files[index].name}`;
    try {
      const payload = await extractFile(files[index]);
      state.batchItems[index].status = "done";
      state.batchItems[index].result = payload.result;
      addHistory(payload.result, payload.filename);
      if (firstCompleted) {
        renderResult(payload.result);
        firstCompleted = false;
      }
    } catch (error) {
      state.batchItems[index].status = "error";
      state.batchItems[index].error = error.message;
      if (files.length === 1) showFailure(error.message);
    }
    renderBatchTray();
  }
  const failed = state.batchItems.filter((item) => item.status === "error").length;
  const completed = state.batchItems.length - failed;
  toast(
    files.length === 1 && failed
      ? state.batchItems[0].error
      : `批量处理完成：成功 ${completed}，失败 ${failed}`,
    failed ? "error" : "success",
  );
  refreshStats();
  setBusy(false);
}

function renderBatchTray() {
  const tray = $("#batch-tray");
  if (state.batchItems.length <= 1) {
    tray.hidden = true;
    return;
  }
  tray.hidden = false;
  const completed = state.batchItems.filter((item) => item.status === "done").length;
  const failed = state.batchItems.filter((item) => item.status === "error").length;
  const active = state.batchItems.filter((item) =>
    ["pending", "processing"].includes(item.status),
  ).length;
  tray.innerHTML = `
    <div class="batch-summary">
      <div>
        <strong>批量任务</strong>
        <span>共 ${state.batchItems.length} 份 · 完成 ${completed} · 失败 ${failed}${active ? ` · 等待 ${active}` : ""}</span>
      </div>
      <button type="button" data-batch-export ${completed ? "" : "disabled"}>导出全部 JSONL</button>
    </div>
    <div class="batch-list">
      ${state.batchItems
        .map((item, index) => {
          const statusText = {
            pending: "等待",
            processing: "处理中",
            done: item.result?.business_valid ? "已完成" : "待复核",
            error: "失败",
          }[item.status];
          return `
            <button type="button" class="batch-item ${escapeHtml(item.status)}" data-batch-index="${index}" ${item.result ? "" : "disabled"}>
              <span class="batch-dot"></span>
              <span><b>${escapeHtml(item.filename)}</b><small>${escapeHtml(item.error || statusText)}</small></span>
            </button>`;
        })
        .join("")}
    </div>`;
}

function handleBatchClick(event) {
  const exportButton = event.target.closest("[data-batch-export]");
  if (exportButton) {
    exportBatchJsonl();
    return;
  }
  const itemButton = event.target.closest("[data-batch-index]");
  if (!itemButton || itemButton.disabled) return;
  const item = state.batchItems[Number(itemButton.dataset.batchIndex)];
  if (item?.result) renderResult(item.result);
}

function exportBatchJsonl() {
  const completed = state.batchItems.filter((item) => item.result);
  if (!completed.length) {
    toast("还没有可导出的结果", "error");
    return;
  }
  const lines = completed.map((item) =>
    JSON.stringify({
      filename: item.filename,
      extraction_id: item.result.extraction_id,
      document_type: item.result.document_type,
      format_valid: item.result.format_valid,
      business_valid: item.result.business_valid,
      data: item.result.data,
      issues: item.result.issues,
    }),
  );
  const blob = new Blob([`${lines.join("\n")}\n`], {
    type: "application/x-ndjson;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `wenxi-batch-${new Date().toISOString().slice(0, 10)}.jsonl`;
  anchor.click();
  URL.revokeObjectURL(url);
  toast(`已导出 ${completed.length} 条 JSONL 结果`);
}

function historyTitle(result, sourceName = "") {
  if (sourceName) return sourceName;
  if (result.document_type === "contract") {
    return result.data?.title || "未命名合同";
  }
  return result.data?.name || "未命名简历";
}

function loadHistory() {
  try {
    const stored = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    state.history = Array.isArray(stored) ? stored.slice(0, 8) : [];
  } catch {
    state.history = [];
  }
  renderHistory();
}

function persistHistory() {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(state.history.slice(0, 8)));
  } catch {
    // Private browsing or storage limits should not block extraction.
  }
}

function addHistory(result, sourceName = "") {
  const item = {
    id: result.extraction_id,
    time: Date.now(),
    title: historyTitle(result, sourceName),
    documentType: result.document_type,
    businessValid: result.business_valid,
    result,
  };
  state.history = [item, ...state.history.filter((entry) => entry.id !== item.id)].slice(0, 8);
  persistHistory();
  renderHistory();
}

function renderHistory() {
  const container = $("#recent-list");
  if (!state.history.length) {
    container.innerHTML = '<p class="recent-empty">处理结果会保存在当前浏览器中</p>';
    return;
  }
  container.innerHTML = state.history
    .map((item) => {
      const time = new Intl.DateTimeFormat("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      }).format(new Date(item.time));
      return `
        <button class="recent-item" type="button" data-history-id="${escapeHtml(item.id)}">
          <span class="recent-type">${item.documentType === "contract" ? "合" : "简"}</span>
          <span><b>${escapeHtml(item.title)}</b><small>${time} · ${item.businessValid ? "已通过" : "待复核"}</small></span>
        </button>`;
    })
    .join("");
}

function restoreHistoryItem(event) {
  const button = event.target.closest("[data-history-id]");
  if (!button) return;
  const item = state.history.find((entry) => entry.id === button.dataset.historyId);
  if (item?.result) {
    renderResult(item.result);
    switchView("workspace");
    $("#workspace-view").scrollTo({ top: 0, behavior: "smooth" });
  }
}

function clearHistory() {
  if (!state.history.length) return;
  state.history = [];
  persistHistory();
  renderHistory();
  toast("最近记录已清空");
}

function setBusy(busy) {
  state.busy = busy;
  $("#run-btn").disabled = busy;
  $("#upload-trigger").disabled = busy;
  $(".run-btn span").textContent = busy ? "正在处理…" : "开始抽取";
}

const loadingStages = [
  ["正在理解文档意图", "识别合同/简历类型并装载业务 Schema"],
  ["正在进行字段抽取", "约束解码器只生成 Schema 允许的结构"],
  ["正在执行双层校验", "分离 JSON 格式合规与业务字段正确性"],
  ["正在定向修复字段", "低置信或失败路径进入最多 N 次回环"],
  ["正在封装最终结果", "整理字段、证据、置信度与执行轨迹"],
];

function showLoading() {
  $("#result-empty").hidden = true;
  $("#result-content").hidden = true;
  $("#result-tools").hidden = true;
  $("#result-loading").hidden = false;
  let step = 0;
  const render = () => {
    const item = loadingStages[step % loadingStages.length];
    $("#loading-title").textContent = item[0];
    $("#loading-detail").textContent = item[1].replace(
      "N",
      $("#max-repairs").value,
    );
    step += 1;
  };
  render();
  clearInterval(state.loadingTimer);
  state.loadingTimer = setInterval(render, 520);
}

function showFailure(message) {
  clearInterval(state.loadingTimer);
  $("#result-loading").hidden = true;
  $("#result-empty").hidden = false;
  $(".result-empty h3").textContent = "抽取未完成";
  $(".result-empty > p").textContent = message;
  $(".flow-preview").hidden = true;
}

function renderResult(result) {
  clearInterval(state.loadingTimer);
  state.result = result;
  $("#result-loading").hidden = true;
  $("#result-empty").hidden = true;
  $("#result-content").hidden = false;
  $("#result-tools").hidden = false;
  $(".result-empty h3").textContent = "抽取结果将在这里生成";
  $(".result-empty > p").textContent =
    "系统会依次执行意图识别、字段抽取、Schema 校验与定向修复，并在超限时安全停止。";
  $(".flow-preview").hidden = false;

  const success = result.format_valid && result.business_valid;
  const banner = $("#result-banner");
  banner.classList.toggle("warning", !success);
  $("#result-kicker").textContent = result.manuallyReviewed
    ? "人工复核完成"
    : success
      ? "处理完成"
      : "需要复核";
  $("#result-title").textContent = success
    ? `${result.document_type === "contract" ? "合同" : "简历"}抽取完成`
    : "已返回最佳结果，仍需人工复核";
  $("#result-subtitle").textContent = success
    ? result.manuallyReviewed
      ? "人工修改已保存，字段类型与业务规则重新校验通过"
      : "格式与业务校验通过，可进入下游系统"
    : result.issues.length
      ? `保留 ${result.issues.length} 个业务问题，请查看下方问题清单`
      : `已达到最大重试次数 ${result.max_repairs}，避免无界回环`;
  $("#doc-kind-badge").textContent = result.document_type === "contract" ? "合同" : "简历";

  const confidence = Number(result.overall_confidence || 0);
  $("#metric-confidence").textContent = `${Math.round(confidence * 100)}%`;
  $("#metric-format").textContent = result.format_valid ? "通过" : "未通过";
  $("#metric-format").className = result.format_valid ? "pass" : "fail";
  $("#metric-business").textContent = result.business_valid ? "通过" : "待复核";
  $("#metric-business").className = result.business_valid ? "pass" : "fail";
  $("#metric-issues").textContent = `${result.issues.length} 个问题`;
  $("#metric-latency").textContent = `${Number(result.latency_ms).toFixed(0)} ms`;
  $("#metric-repairs").textContent = `${result.repair_attempts} 次回环`;
  $("#trace-decoder").textContent = result.decoder;
  $("#trace-list").innerHTML = result.stages.map(renderTrace).join("");

  renderIdentity(result);
  $("#field-grid").innerHTML = result.fields
    .filter((field) => !identityPaths(result.document_type).includes(field.path))
    .map(renderField)
    .join("");
  renderIssues(result);
  $("#schema-name").textContent = result.schema_name;
  $("#json-view").textContent = result.raw_json;
  switchResultTab("fields");
}

function identityPaths(kind) {
  return kind === "contract"
    ? ["title", "contract_no", "amount", "currency", "effective_date", "expiration_date"]
    : ["name", "email", "phone", "location", "headline", "years_of_experience"];
}

function fieldMap(result) {
  return Object.fromEntries(result.fields.map((field) => [field.path, field]));
}

function renderIdentity(result) {
  const fields = fieldMap(result);
  const value = (path) => fields[path]?.value;
  if (result.document_type === "contract") {
    const currency = value("currency") || "";
    const amount = value("amount");
    const dateRange = [value("effective_date"), value("expiration_date")]
      .filter(Boolean)
      .join(" 至 ");
    $("#identity-card").innerHTML = `
      <div class="identity-contract">
        <span class="identity-icon"><svg viewBox="0 0 24 24"><path d="M6 3h9l3 3v15H6zM9 10h6M9 14h6M9 18h4"/></svg></span>
        <div class="identity-main">
          <small>合同编号 · ${escapeHtml(value("contract_no") || "未识别")}</small>
          <h4>${escapeHtml(value("title") || "未识别合同标题")}</h4>
          <p>${escapeHtml(dateRange || "未识别完整有效期")}</p>
        </div>
        <div class="identity-amount">
          <small>${escapeHtml(currency || "CURRENCY")}</small>
          <strong>${amount === null || amount === undefined ? "—" : escapeHtml(Number(amount).toLocaleString("zh-CN"))}</strong>
        </div>
      </div>`;
  } else {
    const contact = [value("phone"), value("email")].filter(Boolean).join(" · ") || "联系方式未识别";
    const years = value("years_of_experience");
    $("#identity-card").innerHTML = `
      <div class="identity-resume">
        <span class="identity-icon"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3"/><path d="M6 20c.6-4 2.6-6 6-6s5.4 2 6 6M5 4h14v16H5z"/></svg></span>
        <div class="identity-main">
          <small>候选人 · ${escapeHtml(value("location") || "所在地未识别")}</small>
          <h4>${escapeHtml(value("name") || "未识别候选人姓名")}</h4>
          <p>${escapeHtml(value("headline") || "未识别求职意向")} · ${escapeHtml(contact)}</p>
        </div>
        <div class="identity-amount">
          <small>工作经验</small>
          <strong>${years === null || years === undefined ? "—" : `${escapeHtml(years)} 年`}</strong>
        </div>
      </div>`;
  }
}

function renderTrace(stage, index) {
  const icons = { completed: "✓", retry: "↻", warning: "!" };
  return `
    <div class="trace-item ${escapeHtml(stage.status)}">
      <span><b>${icons[stage.status] || index + 1} · ${String(index + 1).padStart(2, "0")}</b><i>${Number(stage.duration_ms).toFixed(1)}ms</i></span>
      <strong>${escapeHtml(stage.label)}</strong>
      <p title="${escapeHtml(stage.detail)}">${escapeHtml(stage.detail)}</p>
    </div>`;
}

function renderField(field) {
  const wide = [
    "parties",
    "payment_terms",
    "termination_clause",
    "governing_law",
    "dispute_resolution",
    "summary",
    "skills",
    "work_experience",
    "education",
  ].includes(field.path);
  const evidence = field.evidence
    ? `<div class="field-evidence"><b>原文依据</b>${escapeHtml(field.evidence)}</div>`
    : "";
  return `
    <article class="field-card ${wide ? "wide" : ""} ${escapeHtml(field.status)}">
      <div class="field-head">
        <span>${escapeHtml(field.label)}</span>
        <span class="confidence-pill">${Math.round(Number(field.confidence) * 100)}%</span>
      </div>
      <div class="field-value">${formatFieldValue(field)}</div>
      ${evidence}
    </article>`;
}

function formatFieldValue(field) {
  const value = field.value;
  const empty = `<span class="empty">未识别</span>`;
  if (value === null || value === undefined || value === "") return empty;
  if (field.path === "parties") {
    if (!Array.isArray(value) || !value.length) return empty;
    return `<div class="party-list">${value
      .map(
        (party) => `<div class="party-item"><span class="party-role">${escapeHtml(party.role || "主体")}</span><b>${escapeHtml(party.name)}</b></div>`,
      )
      .join("")}</div>`;
  }
  if (field.path === "skills") {
    if (!Array.isArray(value) || !value.length) return empty;
    return `<div class="skill-tags">${value.map((skill) => `<span class="skill-tag">${escapeHtml(skill)}</span>`).join("")}</div>`;
  }
  if (field.path === "work_experience") {
    if (!Array.isArray(value) || !value.length) return empty;
    return `<div class="history-list">${value
      .map(
        (work) => `
          <div class="history-item">
            <div class="history-top"><strong>${escapeHtml(work.company || "未知公司")}</strong><span>${escapeHtml(work.start_date || "—")} — ${escapeHtml(work.end_date || "—")}</span></div>
            <small>${escapeHtml(work.title || "职位未识别")}</small>
            ${work.highlights?.length ? `<ul>${work.highlights.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>` : ""}
          </div>`,
      )
      .join("")}</div>`;
  }
  if (field.path === "education") {
    if (!Array.isArray(value) || !value.length) return empty;
    return `<div class="history-list">${value
      .map(
        (education) => `
          <div class="history-item">
            <div class="history-top"><strong>${escapeHtml(education.school || "未知学校")}</strong><span>${escapeHtml(education.start_date || "—")} — ${escapeHtml(education.end_date || "—")}</span></div>
            <small>${escapeHtml([education.degree, education.major].filter(Boolean).join(" · ") || "专业信息未识别")}</small>
          </div>`,
      )
      .join("")}</div>`;
  }
  if (Array.isArray(value)) {
    if (!value.length) return empty;
    return `<div class="text-list">${value.map((item) => `<p><span>${escapeHtml(item)}</span></p>`).join("")}</div>`;
  }
  if (field.path === "years_of_experience") return `${escapeHtml(value)} 年`;
  if (typeof value === "number") return escapeHtml(value.toLocaleString("zh-CN"));
  return escapeHtml(value);
}

function renderIssues(result) {
  const panel = $("#issues-panel");
  panel.classList.toggle("has-issues", result.issues.length > 0);
  if (!result.issues.length) {
    panel.innerHTML = `<strong>业务校验通过</strong><p>未发现金额、日期、联系方式、必填字段或条款完整性问题。</p>`;
    return;
  }
  panel.innerHTML = `
    <strong>业务问题清单 · ${result.issues.length}</strong>
    ${result.issues
      .map((issue) => `<p><b>${escapeHtml(issue.path)}</b> · ${escapeHtml(issue.message)}</p>`)
      .join("")}`;
}

function switchResultTab(tab) {
  $$(".result-tabs button").forEach((button) => {
    button.classList.toggle("active", button.dataset.resultTab === tab);
  });
  $$(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `${tab}-tab`);
  });
}

function currentJson() {
  if (!state.result) return "";
  try {
    return JSON.stringify(JSON.parse(state.result.raw_json), null, 2);
  } catch {
    return state.result.raw_json;
  }
}

async function copyJson() {
  const text = currentJson();
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    toast("结构化 JSON 已复制");
  } catch {
    toast("浏览器未允许复制，请打开标准 JSON 标签手动复制", "error");
  }
}

function downloadJson() {
  if (!state.result) return;
  const blob = new Blob([currentJson()], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${state.result.document_type}-${state.result.extraction_id}.json`;
  anchor.click();
  URL.revokeObjectURL(url);
  toast("JSON 文件已生成");
}

function openReview() {
  if (!state.result) return;
  $("#review-json").value = JSON.stringify(state.result.data, null, 2);
  $("#review-error").hidden = true;
  $("#review-error").textContent = "";
  $("#review-dialog").showModal();
  $("#review-json").focus();
}

async function saveReview() {
  if (!state.result) return;
  const errorNode = $("#review-error");
  let edited;
  try {
    edited = JSON.parse($("#review-json").value);
    if (!edited || Array.isArray(edited) || typeof edited !== "object") {
      throw new Error("最外层必须是 JSON 对象");
    }
  } catch (error) {
    errorNode.textContent = `JSON 无法解析：${error.message}`;
    errorNode.hidden = false;
    return;
  }

  const confidence = Object.fromEntries(
    state.result.fields.map((field) => [field.path, field.confidence]),
  );
  const evidence = Object.fromEntries(
    state.result.fields.map((field) => [field.path, field.evidence || ""]),
  );
  $("#review-save-btn").disabled = true;
  try {
    const review = await api("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        document_type: state.result.document_type,
        data: edited,
        confidence,
        evidence,
      }),
    });
    const data = review.format_valid ? review.data : edited;
    const issuePaths = new Set(review.issues.map((issue) => issue.path));
    const nextFields = state.result.fields.map((field) => {
      const hasValue = Object.hasOwn(data, field.path);
      const nextValue = hasValue ? data[field.path] : field.value;
      const changed = JSON.stringify(nextValue) !== JSON.stringify(field.value);
      const invalid = [...issuePaths].some(
        (path) => path === field.path || path.startsWith(`${field.path}.`),
      );
      return {
        ...field,
        value: nextValue,
        confidence: changed ? 1 : field.confidence,
        evidence: changed ? "人工复核修改" : field.evidence,
        status: invalid
          ? "invalid"
          : changed
            ? "accepted"
            : field.status,
      };
    });
    const updated = {
      ...state.result,
      data,
      fields: nextFields,
      issues: review.issues,
      format_valid: review.format_valid,
      business_valid: review.business_valid,
      overall_confidence:
        nextFields.length > 0
          ? nextFields.reduce((sum, field) => sum + field.confidence, 0) /
            nextFields.length
          : state.result.overall_confidence,
      manuallyReviewed: true,
      raw_json: JSON.stringify(
        {
          data,
          confidence: Object.fromEntries(
            nextFields.map((field) => [field.path, field.confidence]),
          ),
          evidence: Object.fromEntries(
            nextFields.map((field) => [field.path, field.evidence || ""]),
          ),
        },
        null,
        2,
      ),
    };
    state.result = updated;
    renderResult(updated);
    addHistory(updated);
    $("#review-dialog").close();
    toast(
      review.business_valid
        ? "人工复核已保存，业务校验通过"
        : `人工复核已保存，仍有 ${review.issues.length} 个问题`,
      review.business_valid ? "success" : "error",
    );
  } catch (error) {
    errorNode.textContent = error.message;
    errorNode.hidden = false;
  } finally {
    $("#review-save-btn").disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", initialize);

