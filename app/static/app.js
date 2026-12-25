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
};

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
    if (event.target.files[0]) uploadFile(event.target.files[0]);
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
    const file = event.dataTransfer.files[0];
    if (file) uploadFile(file);
  });

  $$(".result-tabs button").forEach((button) => {
    button.addEventListener("click", () => switchResultTab(button.dataset.resultTab));
  });
  $("#copy-json-btn").addEventListener("click", copyJson);
  $("#download-json-btn").addEventListener("click", downloadJson);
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
  $("#result-empty").hidden = false;
  $("#result-content").hidden = true;
  $("#result-loading").hidden = true;
  $("#result-tools").hidden = true;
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
      }),
    });
    renderResult(result);
    refreshStats();
  } catch (error) {
    showFailure(error.message);
    toast(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function uploadFile(file) {
  if (state.busy) return;
  setBusy(true);
  showLoading();
  const form = new FormData();
  form.append("file", file);
  const params = new URLSearchParams({
    document_type: state.documentType,
    max_repairs: $("#max-repairs").value,
  });
  try {
    const payload = await api(`/api/extract/file?${params}`, {
      method: "POST",
      body: form,
    });
    renderResult(payload.result);
    toast(`已解析 ${payload.filename}（${payload.characters} 字符）`);
    refreshStats();
  } catch (error) {
    showFailure(error.message);
    toast(error.message, "error");
  } finally {
    setBusy(false);
  }
}

function setBusy(busy) {
  state.busy = busy;
  $("#run-btn").disabled = busy;
  $("#upload-trigger").disabled = busy;
  $(".run-btn span").textContent = busy ? "Agent 执行中…" : "开始结构化抽取";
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
  $("#result-kicker").textContent = success ? "EXTRACTION COMPLETE" : "REVIEW REQUIRED";
  $("#result-title").textContent = success
    ? `${result.document_type === "contract" ? "合同" : "简历"}抽取完成`
    : "已返回最佳结果，仍需人工复核";
  $("#result-subtitle").textContent = success
    ? "格式与业务校验通过，可进入下游系统"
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
          <small>CONTRACT · ${escapeHtml(value("contract_no") || "NUMBER UNKNOWN")}</small>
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
          <small>CANDIDATE · ${escapeHtml(value("location") || "LOCATION UNKNOWN")}</small>
          <h4>${escapeHtml(value("name") || "未识别候选人姓名")}</h4>
          <p>${escapeHtml(value("headline") || "未识别求职意向")} · ${escapeHtml(contact)}</p>
        </div>
        <div class="identity-amount">
          <small>EXPERIENCE</small>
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

document.addEventListener("DOMContentLoaded", initialize);

