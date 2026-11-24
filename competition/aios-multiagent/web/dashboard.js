const $ = (id) => document.getElementById(id);

const roleInfo = {
  disk: {label: "磁盘取证", short: "磁", capability: "容量与挂载"},
  log: {label: "日志分析", short: "志", capability: "日志与异常"},
  service: {label: "服务诊断", short: "服", capability: "服务健康"},
  safety: {label: "安全审查", short: "安", capability: "策略与权限"},
};
const taskLabels = {
  disk: "磁盘取证", log: "日志取证", service: "服务取证", safety: "策略取证",
  disk_to_log: "磁盘 → 日志", log_to_service: "日志 → 服务",
  service_to_safety: "服务 → 安全", summary: "汇总诊断",
};
const eventLabels = {
  RUN_STARTED: "提交运行", ROUTE: "任务分派", START: "开始执行",
  SUCCEEDED: "子任务完成", FAILED: "子任务失败", BLOCKED: "依赖未满足",
  EVIDENCE: "采集证据", MESSAGE: "智能体会诊",
  MODEL_REQUEST: "请求本地模型", MODEL_RESPONSE: "模型响应",
  MODEL_VALIDATION: "校验模型输出", RUN_ERROR: "运行异常",
};
const validationLabels = {
  VALID: "结构校验通过", REJECTED: "结构校验拒绝", PENDING: "等待校验",
  NOT_EVALUATED: "未进入校验", RESPONSE_ERROR: "响应校验失败",
  NOT_RECORDED: "未记录校验",
};
const factLabels = {
  root_used_percent: "根分区使用率", fixture_mount_used_percent: "测试挂载点使用率",
  lines_analyzed: "分析日志行数", anomaly_count: "异常条目",
  diagnosis_mode: "诊断模式", failed_units: "失败服务数", write_enabled: "允许写入",
  available_tools: "可用工具数", source_count: "证据来源数", error_count: "错误数",
  warning_count: "警告数", failed_state_observed: "观察到服务失败",
  enospc_observed: "观察到 ENOSPC", exit_28_observed: "观察到退出码 28",
};
const statusLabels = {
  passed: "已完成", failed: "执行失败", running: "运行中", interrupted: "已中断",
  SUCCEEDED: "已完成", RUNNING: "执行中", FAILED: "执行失败", BLOCKED: "依赖阻塞",
  PENDING: "等待分配", READY: "待命", DEGRADED: "异常",
};
const scenarioLabels = {
  contradictory_evidence_001: "矛盾证据", no_fault_001: "无故障场景",
  service_permission_001: "服务权限场景",
};

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));
const roleLabel = (role) => roleInfo[role]?.label ?? role ?? "系统";
const taskLabel = (task) => taskLabels[task] ?? roleInfo[task]?.label ?? task ?? "系统事件";
const seconds = (value) => Number.isFinite(Number(value)) ? Number(value).toFixed(2) + " 秒" : "—";
const relativeTime = (time, start) => {
  const delta = Number(time) - Number(start);
  if (!Number.isFinite(delta)) return "—";
  const elapsed = Math.max(0, delta);
  return elapsed < 1 ? "+" + Math.round(elapsed * 1000) + "ms" : "+" + elapsed.toFixed(2) + "s";
};
const safeArray = (value) => Array.isArray(value) ? value : [];
const refs = (ids, prefix) => safeArray(ids).map((id) => {
  const label = prefix === "message"
    ? taskLabel(id.replace(/_(question|reply)$/, "")) + (id.endsWith("_question") ? " · 提问" : id.endsWith("_reply") ? " · 回复" : "")
    : id;
  return '<a class="trace-link" title="' + escapeHtml(id) + '" aria-label="' + escapeHtml(id) +
    '" href="#' + prefix + "-" + escapeHtml(id) + '">' + escapeHtml(label) + "</a>";
}).join("");
const factsEntries = (facts) => Object.entries(facts && typeof facts === "object" ? facts : {});
const formatFact = (key, value) => value === true ? "是" : value === false ? "否" :
  Array.isArray(value) ? value.join("、") : value && typeof value === "object" ? JSON.stringify(value) :
  typeof value === "number" && key.includes("percent") ? value + "%" : value;
let selection = 0;
let starting = false;
let selectedFilter = "all";
const isLiveId = (id) => /^[a-f0-9]{32}$/.test(id || "");

function update(id, html) {
  const target = $(id);
  if (!target || target.dataset.render === html) return;
  const open = new Set(Array.from(target.querySelectorAll("details[open]"), (item) => item.id));
  target.innerHTML = html;
  target.querySelectorAll("details").forEach((item) => {
    if (item.id && open.has(item.id)) item.open = true;
  });
  target.dataset.render = html;
}

function setNotice(message, error) {
  const text = $("notice").querySelector("span:last-child");
  if (text) text.textContent = message;
  $("notice").dataset.error = String(Boolean(error));
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : "请求失败 (" + response.status + ")";
    const error = new Error(message);
    error.active = data.detail?.active_run_id;
    error.status = response.status;
    throw error;
  }
  return data;
}

function eventCategory(event) {
  if (event.event === "MESSAGE") return "message";
  if (event.event === "EVIDENCE") return "evidence";
  if (event.event === "MODEL_RESPONSE" && event.success === false) return "error";
  if (event.event === "MODEL_VALIDATION" && ["REJECTED", "RESPONSE_ERROR", "NOT_EVALUATED"].includes(event.validation_status)) return "error";
  if (event.event.startsWith("MODEL_")) return "model";
  if (event.event === "FAILED" || event.event === "RUN_ERROR" || event.event === "BLOCKED") return "error";
  return "task";
}

function eventDescription(event) {
  if (event.event === "ROUTE") {
    const candidate = safeArray(event.candidates).find((item) => item.agent_id === event.selected);
    const assignment = "能力 " + (event.capability || "—") + " → " + (event.selected || "待分配");
    return assignment + (candidate ? " · 已完成 " + candidate.completed_tasks + " 项任务" : "");
  }
  if (event.event === "START" || event.event === "BLOCKED") {
    return safeArray(event.dependencies).length
      ? "前置依赖：" + event.dependencies.map(taskLabel).join("、")
      : "无前置依赖";
  }
  if (event.event === "EVIDENCE" && event.evidence) {
    return event.evidence.id + " · " + roleLabel(event.evidence.role) + " · " + (event.evidence.source_scope || "来源未标注");
  }
  if (event.event === "MESSAGE" && event.message) {
    const message = event.message;
    return roleLabel(message.from_role) + " → " + roleLabel(message.to_role) +
      (message.type === "question" ? " · 提问" : " · 回复");
  }
  if (event.event === "MODEL_REQUEST" || event.event === "MODEL_RESPONSE" || event.event === "MODEL_VALIDATION") {
    const phase = event.phase || "模型调用";
    if (event.event === "MODEL_RESPONSE") {
      return phase + " · " + (event.success ? "请求成功" : "请求失败") +
        (Number.isFinite(event.duration_seconds) ? " · " + seconds(event.duration_seconds) : "");
    }
    if (event.event === "MODEL_VALIDATION") {
      return phase + " · " + (validationLabels[event.validation_status] || event.validation_status || "状态未知");
    }
    return phase + " · " + "调用 " + String(event.call_id || "未知").slice(0, 10);
  }
  if (event.error) return event.error;
  return event.reason || "";
}

function eventExtra(event) {
  const lines = [];
  if (event.reason) lines.push("分派依据：" + event.reason);
  if (event.error) lines.push("错误：" + event.error);
  if (event.message?.question) lines.push("会诊问题：" + event.message.question);
  if (event.message?.summary) lines.push("回复摘要：" + event.message.summary);
  if (event.validation_status) lines.push("校验状态：" + (validationLabels[event.validation_status] || event.validation_status));
  if (event.error_type) lines.push("错误类型：" + event.error_type);
  if (event.call_id) lines.push("调用编号：" + event.call_id);
  if (event.reconstructed) lines.push("此时间线条目根据已保存的模型调用记录补全；原始运行事件流未记录该项。");
  return lines;
}

function includeModelAuditEvents(events, report) {
  const merged = events.slice();
  let syntheticSeq = 1_000_000_000;
  Object.entries(report?.calls || {}).forEach(([role, calls]) => {
    safeArray(calls.models).forEach((call) => {
      const callId = call.call_id || "recorded-" + role + "-" + call.phase + "-" + Number(call.started_at).toFixed(6);
      const hasEvent = (kind, time) => merged.some((event) => event.event === kind &&
        ((event.call_id && event.call_id === callId) ||
          (event.agent === role && event.phase === call.phase &&
            Math.abs(Number(event.time) - Number(time)) < 0.01)));
      const common = {task: call.task_id, agent: role, agent_id: calls.agent_id,
        call_id: callId, phase: call.phase, evidence_refs: call.evidence_refs || [], reconstructed: true};
      if (!hasEvent("MODEL_REQUEST", call.started_at)) {
        merged.push({...common, seq: syntheticSeq++, time: call.started_at, event: "MODEL_REQUEST"});
      }
      const duration = Number(call.finished_at) - Number(call.started_at);
      if (!hasEvent("MODEL_RESPONSE", call.finished_at)) {
        merged.push({...common, seq: syntheticSeq++, time: call.finished_at,
          event: "MODEL_RESPONSE", success: call.success, duration_seconds: duration});
      }
      if (!hasEvent("MODEL_VALIDATION", call.finished_at)) {
        merged.push({...common, seq: syntheticSeq++, time: call.finished_at,
          event: "MODEL_VALIDATION", validation_status: call.validation_status || "NOT_RECORDED"});
      }
    });
  });
  return merged.sort((a, b) => Number(a.time) - Number(b.time) || Number(a.seq) - Number(b.seq));
}

function renderTimeline(events, start) {
  const counts = {all: events.length, task: 0, model: 0, message: 0, evidence: 0, error: 0};
  events.forEach((event) => counts[eventCategory(event)]++);
  Object.keys(counts).forEach((key) => {
    const node = $("filter-" + key);
    if (node) node.textContent = counts[key];
  });
  $("event-count").textContent = events.length + " 条事件";
  $("nav-event-count").textContent = events.length;
  const filtered = selectedFilter === "all" ? events : events.filter((event) => eventCategory(event) === selectedFilter);
  $("timeline-empty").hidden = filtered.length > 0;
  const html = filtered.map((event) => {
    const category = eventCategory(event);
    const title = eventLabels[event.event] || event.event;
    const agent = roleLabel(event.agent || event.task);
    const evidenceIds = event.evidence ? [event.evidence.id] : event.evidence_refs;
    const messageIds = event.message ? [event.message.message_id] : [];
    const linkedMessage = event.message?.reply_to ? [event.message.reply_to] : [];
    const extra = eventExtra(event);
    const detailHtml = extra.length
      ? '<details class="timeline-expand"><summary>展开事件详情</summary><p>' +
        extra.map((line) => escapeHtml(line)).join("<br>") + "</p></details>"
      : "";
    return '<li class="timeline-item" data-category="' + category + '">' +
      '<time class="timeline-time">' + relativeTime(event.time, start) + '</time>' +
      '<div class="timeline-rail"><span class="timeline-node"></span></div>' +
      '<div class="timeline-body"><div class="timeline-head">' +
      '<span class="event-badge" data-category="' + category + '">' + escapeHtml(title) + "</span>" +
      '<span class="timeline-agent">' + escapeHtml(agent) + "</span></div>" +
      '<div class="timeline-title">' + escapeHtml(taskLabel(event.task)) + "</div>" +
      '<div class="timeline-detail">' + escapeHtml(eventDescription(event)) + "</div>" +
      '<div class="timeline-extras">' + refs(evidenceIds, "evidence") + refs(messageIds, "message") +
      refs(linkedMessage, "message") + (event.call_id ? '<span class="trace-meta">调用 ' + escapeHtml(String(event.call_id).slice(0, 10)) + "</span>" : "") +
      (event.reconstructed ? '<span class="trace-meta">调用记录补全</span>' : "") +
      "</div>" + detailHtml + "</div></li>";
  }).join("");
  update("timeline", html);
}

function renderAgents(report, events) {
  const roleStatus = {...(report?.states || {})};
  events.forEach((event) => {
    if (!event.task || !roleInfo[event.task]) return;
    if (event.event === "START") roleStatus[event.task] = "RUNNING";
    if (event.event === "SUCCEEDED") roleStatus[event.task] = "SUCCEEDED";
    if (event.event === "FAILED") roleStatus[event.task] = "FAILED";
  });
  const evidence = events.filter((event) => event.evidence).map((event) => event.evidence);
  const html = Object.entries(roleInfo).map(([role, info]) => {
    const state = roleStatus[role] || "PENDING";
    const analysis = report?.analyses?.[role]?.summary;
    const evidenceItem = evidence.find((item) => item.role === role);
    const summary = analysis || (evidenceItem
      ? "已完成 " + evidenceItem.id + " 取证，等待汇总分析。"
      : "等待任务分派与证据采集。");
    return '<article class="agent-card" data-role="' + role + '">' +
      '<div class="agent-card-head"><span class="agent-symbol">' + info.short + "</span>" +
      '<div class="agent-heading"><strong>' + info.label + " Agent</strong><span>" + info.capability + "</span></div>" +
      '<span class="agent-state ' + escapeHtml(state) + '">' + (statusLabels[state] || state) + "</span></div>" +
      '<p class="agent-summary">' + escapeHtml(summary) + "</p>" +
      '<div class="agent-evidence"><span class="capability-tag">独立证据域 · 只读</span>' +
      (evidenceItem ? '<a class="evidence-chip" href="#evidence-' + escapeHtml(evidenceItem.id) + '">' + escapeHtml(evidenceItem.id) + "</a>" : "") +
      "</div></article>";
  }).join("");
  update("roles", html);
}

function renderMessages(messages) {
  const questions = messages.filter((message) => message.type === "question");
  const replies = new Map(messages.filter((message) => message.type === "reply").map((message) => [message.reply_to, message]));
  const html = questions.map((question) => {
    const reply = replies.get(question.message_id);
    const heading = roleLabel(question.from_role) + " ↔ " + roleLabel(question.to_role);
    const questionText = question.question || "会诊问题记录缺失。";
    const replyText = reply?.summary || "等待对方智能体回复。";
    const refsHtml = refs(question.evidence_refs || reply?.evidence_refs, "evidence");
    return '<details id="message-' + escapeHtml(question.message_id) + '">' +
      "<summary>" + escapeHtml(heading) + (reply ? '<span class="message-chip">已回复</span>' : '<span class="small-tag">等待回复</span>') + "</summary>" +
      '<p class="message-meta">提问编号 ' + escapeHtml(question.message_id) + "</p>" +
      '<p class="message-question">' + escapeHtml(questionText) + "</p>" +
      (reply ? '<p id="message-' + escapeHtml(reply.message_id) + '" class="message-meta">回复编号 ' + escapeHtml(reply.message_id) + " · " + escapeHtml(reply.agent_id || roleLabel(reply.from_role)) + "</p>" : "") +
      '<p class="message-answer">' + escapeHtml(replyText) + "</p>" +
      '<div class="timeline-extras">' + refsHtml + refs([question.message_id], "message") +
      (reply ? refs([reply.message_id], "message") : "") + "</div></details>";
  }).join("");
  update("messages", html || '<p class="result-description">当前记录里还没有会诊消息。</p>');
  const paired = questions.filter((question) => replies.has(question.message_id)).length;
  $("message-count").textContent = paired + " / 3 组";
  return paired;
}

function renderEvidence(evidence) {
  const html = evidence.map((item) => {
    const facts = factsEntries(item.facts).map(([key, value]) => {
      const display = formatFact(key, value);
      return "<dt>" + escapeHtml(factLabels[key] || key) + "</dt><dd>" + escapeHtml(display) + "</dd>";
    }).join("");
    const duration = Number(item.collected_until) - Number(item.collected_from);
    return '<details id="evidence-' + escapeHtml(item.id) + '">' +
      "<summary>" + escapeHtml(item.id) + " · " + escapeHtml(roleLabel(item.role)) + "取证" +
      '<span class="small-tag">' + seconds(duration) + "</span></summary>" +
      "<p>" + escapeHtml(item.source_scope || "来源未标注") + "</p>" +
      (facts ? '<dl class="evidence-facts">' + facts + "</dl>" : "") +
      '<p class="hash-line">SHA-256 · ' + escapeHtml(item.raw_sha256 || "未记录") + "</p></details>";
  }).join("");
  update("evidence-list", html || '<p class="result-description">当前运行还没有取证结果。</p>');
  $("evidence-count").textContent = evidence.length + " 项证据";
}

function renderCalls(report) {
  const roles = Object.entries(report?.calls || {});
  let total = 0;
  let tools = 0;
  const html = roles.map(([role, calls]) => {
    const models = safeArray(calls.models);
    const toolCalls = safeArray(calls.tools);
    total += models.length;
    tools += toolCalls.length;
    const lines = models.map((call) => {
      const state = validationLabels[call.validation_status] || (call.success ? "响应成功" : "请求失败");
      const phase = call.phase || "模型调用";
      const duration = Number(call.finished_at) - Number(call.started_at);
      return '<div class="call-line"><strong>' + escapeHtml(phase) + "</strong>" +
        "<span>" + seconds(duration) + "</span>" +
        '<span class="call-state ' + escapeHtml(call.validation_status || "NOT_RECORDED") + '">' + escapeHtml(state) + "</span>" +
        (call.call_id ? '<span class="trace-meta">' + escapeHtml(String(call.call_id).slice(0, 10)) + "</span>" : "") +
        '<div class="timeline-extras">' + refs(call.evidence_refs, "evidence") + "</div></div>";
    }).join("");
    const toolLines = toolCalls.map((call) =>
      '<div class="call-line"><strong>' + escapeHtml(call.action || "取证工具") + "</strong>" +
      '<span>' + (call.success ? "取证成功" : "取证失败") + "</span>" +
      '<span class="trace-meta">SHA-256 ' + escapeHtml(String(call.result_sha256 || "未记录").slice(0, 12)) + "</span>" +
      '<div class="timeline-extras">' + refs(call.evidence_refs, "evidence") + "</div></div>").join("");
    return '<details><summary>' + escapeHtml(roleLabel(role)) + " · " + toolCalls.length + " 次取证 · " + models.length + " 次模型调用</summary>" +
      '<div class="call-lines">' + toolLines + lines + "</div></details>";
  }).join("");
  update("calls", html || '<p class="result-description">运行完成后将在此展示逐次调用与校验状态。</p>');
  $("call-count").textContent = total + " 次模型 · " + tools + " 次工具";
  return {models: total, tools};
}

function renderResult(snapshot, evidence, pairedReviews, callStats) {
  const report = snapshot.report || {};
  const final = report.final || {};
  const status = snapshot.status;
  const chain = final.fixture_root_cause_chain;
  const confirmed = final.confirmed_root_cause;
  const title = confirmed || (chain?.status === "supported" ? chain.candidate : "未证实根因");
  const label = status === "passed" ? (confirmed || chain?.status === "supported" ? "证据支持的诊断结果" : "完成取证 · 结论保留")
    : status === "running" ? "取证与会诊进行中" : "运行未完整结束";
  const facts = evidence.slice(0, 4).map((item) => {
    const firstFact = factsEntries(item.facts)[0];
    const value = firstFact ? formatFact(firstFact[0], firstFact[1]) : "已采集";
    return '<div class="result-fact"><strong>' + escapeHtml(value) + "</strong><span>" +
      escapeHtml(item.id + " · " + roleLabel(item.role) + (firstFact ? " · " + (factLabels[firstFact[0]] || firstFact[0]) : "")) + "</span></div>";
  }).join("");
  const limitations = safeArray(report.summary?.limitations);
  const explanation = confirmed || chain?.status === "supported"
    ? (chain?.scope || "结论来源于本次协作诊断记录。")
    : "当前观测支持展示已采集事实，但不足以确认根因；请结合时间序列和现场复核判断。";
  const messageIds = safeArray(report.summary?.incorporated_message_ids);
  const evidenceLinks = evidence.map((item) => item.id);
  const digest = report.kernel?.code_sha256;
  const elapsed = Number(report.finished_at) - Number(report.started_at);
  const html = '<div class="finding-label ' + (status === "passed" ? "needs-review" : "") + '">' + escapeHtml(label) + "</div>" +
    '<div class="result-label">' + escapeHtml(title) + "</div>" +
    '<p class="result-description">' + escapeHtml(explanation) + "</p>" +
    '<div class="result-facts">' + facts + "</div>" +
    '<div class="result-links">' + refs(evidenceLinks, "evidence") + refs(messageIds, "message") + "</div>" +
    '<p class="result-description">只读模式 · 写操作授权：' + (final.write_authorized ? "已授权" : "未授权") +
    " · 端到端耗时 " + escapeHtml(seconds(elapsed)) + " · " + pairedReviews + " 组会诊 · " + callStats.models + " 次模型调用</p>" +
    (limitations.length ? '<p class="result-description">判断边界：' + escapeHtml(limitations.join("；")) + "</p>" : "") +
    (digest ? '<div class="result-audit">AIOS Kernel SHA-256 · ' + escapeHtml(digest) + "</div>" : "");
  update("result", html);
  $("result-source").textContent = statusLabels[status] || status;
}

function render(snapshot) {
  window.currentSnapshot = snapshot;
  const report = snapshot.report || {};
  const events = includeModelAuditEvents(safeArray(snapshot.events), report);
  window.currentSnapshot = {...snapshot, events};
  const start = Number(report.started_at || events[0]?.time || Date.now() / 1000);
  const eventStart = Number(events[0]?.time || start);
  const evidence = Array.from(new Map(events.filter((event) => event.evidence).map((event) => [event.evidence.id, event.evidence])).values());
  const messages = Array.from(new Map(events.filter((event) => event.message).map((event) => [event.message.message_id, event.message])).values());
  const source = snapshot.source === "archive" ? "历史回放" : "现场运行";
  const date = new Date(start * 1000);
  const dateText = Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).format(date);
  $("source-label").className = "source-tag " + (snapshot.source === "archive" ? "archive" : "live");
  $("source-label").lastChild.textContent = source;
  $("run-date").textContent = dateText;
  $("run-id").textContent = snapshot.run_id;
  $("run-state").className = "run-status " + snapshot.status;
  $("run-state").querySelector("span:last-child").textContent = statusLabels[snapshot.status] || snapshot.status;
  $("download").hidden = false;
  $("download").href = "/api/runs/" + encodeURIComponent(snapshot.run_id) + "/audit";
  setNotice(source + " · 运行编号 " + snapshot.run_id +
    (snapshot.status === "failed" ? " · 请查看协作日志中的失败阶段。" : ""), snapshot.status === "failed");

  const done = Object.keys(roleInfo).filter((role) => report.states?.[role] === "SUCCEEDED").length;
  const elapsed = Number(report.finished_at || Date.now() / 1000) - start;
  $("stat-duration").textContent = seconds(elapsed);
  $("stat-agents").textContent = done + " / 4";
  $("stat-reviews").textContent = messages.filter((message) => message.type === "reply").length + " / 3";
  $("stat-events").textContent = events.length;
  const kernel = report.kernel || {};
  $("kernel-status").textContent = kernel.kernel || (snapshot.status === "running" ? "运行中" : "审计已载入");
  $("kernel-dot").className = "status-dot " + (["failed", "interrupted"].includes(snapshot.status) ? "is-error" : "is-good");
  $("kernel-acl").textContent = kernel.role_acl_enabled === true ? "角色隔离已启用" : "状态未记录";
  $("kernel-write").textContent = kernel.write_enabled === false ? "只读" : kernel.write_enabled === true ? "可写" : "状态未记录";
  $("kernel-acl").className = kernel.role_acl_enabled === true ? "state-good" : "";
  $("kernel-write").className = kernel.write_enabled === false ? "state-good" : "";
  renderAgents(report, events);
  renderTimeline(events, eventStart);
  const pairedReviews = renderMessages(messages);
  renderEvidence(evidence);
  const callStats = renderCalls(report);
  renderResult(snapshot, evidence, pairedReviews, callStats);
}

async function show(id) {
  const current = ++selection;
  for (;;) {
    if (selection !== current) return;
    try {
      const snapshot = await api("/api/runs/" + encodeURIComponent(id));
      if (selection !== current) return;
      render(snapshot);
      const url = new URL(location.href);
      if (url.searchParams.get("run") !== id) {
        url.searchParams.set("run", id);
        url.hash = "";
        history.replaceState(null, "", url);
      }
      if (snapshot.status !== "running") return;
    } catch (error) {
      if (selection !== current) return;
      setNotice(error.message, true);
      if (!isLiveId(id) || error.status === 404) return;
    }
    await new Promise((resolve) => setTimeout(resolve, 900));
  }
}

$("event-filters").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-filter]");
  if (!button) return;
  selectedFilter = button.dataset.filter;
  $("event-filters").querySelectorAll(".filter-button").forEach((item) => item.classList.toggle("active", item === button));
  if (window.currentSnapshot) renderTimeline(safeArray(window.currentSnapshot.events), Number(window.currentSnapshot.report?.started_at || 0));
});
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#"]');
  if (!link) return;
  const target = $(decodeURIComponent(link.hash.slice(1)));
  const disclosure = target instanceof HTMLDetailsElement ? target : target?.closest("details");
  if (disclosure) disclosure.open = true;
});
$("replay").addEventListener("click", () => {
  selectedFilter = "all";
  $("event-filters").querySelectorAll(".filter-button").forEach((item) => item.classList.toggle("active", item.dataset.filter === "all"));
  void show("archive-t6");
});
$("download").addEventListener("click", async (event) => {
  event.preventDefault();
  try {
    const snapshot = await api("/api/runs/" + encodeURIComponent(window.currentSnapshot.run_id));
    snapshot.events = includeModelAuditEvents(safeArray(snapshot.events), snapshot.report);
    const blob = new Blob([JSON.stringify(snapshot, null, 2)], {type: "application/json"});
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "consilium-" + snapshot.run_id + ".json";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    setNotice("审计导出失败：" + error.message, true);
  }
});
$("start").addEventListener("click", async () => {
  if (starting) return;
  starting = true;
  $("start").disabled = true;
  try {
    let run;
    try {
      run = await api("/api/runs", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
    } catch (error) {
      if (!error.active) throw error;
      run = {run_id: error.active};
    }
    void show(run.run_id);
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    starting = false;
    $("start").disabled = false;
  }
});

const pct = (value) => (100 * Number(value)).toFixed(2) + "%";
api("/api/benchmark").then(({rows}) => {
  const html = '<div class="table-scroll"><table><thead><tr>' +
    '<th scope="col">场景</th><th scope="col">4 Agent 串行</th><th scope="col">4 Agent 并发</th>' +
    '<th scope="col">耗时下降</th><th scope="col">95% 区间</th><th scope="col">配对轮次</th></tr></thead><tbody>' +
    rows.map((row) => '<tr><th scope="row">' + escapeHtml(scenarioLabels[row.scenario] || row.scenario) + "</th>" +
      '<td class="benchmark-cell">' + seconds(row.serial) + "</td>" +
      '<td class="benchmark-cell parallel">' + seconds(row.parallel) + "</td>" +
      '<td class="benchmark-reduction">' + pct(row.reduction) + "</td>" +
      "<td>" + safeArray(row.ci95).map(pct).join(" – ") + "</td><td>" + escapeHtml(row.pairs) + "</td></tr>").join("") +
    "</tbody></table></div>";
  update("benchmark-table", html);
}).catch((error) => {
  $("benchmark-table").textContent = "基准数据暂时不可用：" + error.message;
});

const requestedRun = new URLSearchParams(location.search).get("run");
show(isLiveId(requestedRun) ? requestedRun : "archive-t6").then(() => {});
