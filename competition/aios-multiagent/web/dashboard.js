const verificationReasons = {
  complete_operation_chain: "全部失败操作都有对应证据",
  target_healthy: "目标服务正常，无需归因",
  target_unobserved: "尚未观测到目标状态",
  assessment_incomplete: "诊断未完成或仍有待取证项",
  no_model_candidates: "模型尚未提出候选原因",
  incomplete_evidence: "缺少可核对的操作与路径证据",
  operation_not_uniquely_supported: "存在缺失、冲突或不支持的操作证据",
  uncorroborated_candidate: "候选原因包含证据未支持的对象"
};

const $ = (id) => document.getElementById(id);

const roleInfo = {
  disk: {label: "磁盘取证", short: "磁", capability: "容量与挂载"},
  log: {label: "日志分析", short: "志", capability: "日志与异常"},
  service: {label: "服务诊断", short: "服", capability: "服务健康"},
  safety: {label: "安全审查", short: "安", capability: "策略与权限"},
  generalist: {label: "主诊断", short: "诊", capability: "证据汇总与复核"},
};
const taskLabels = {
  diagnosis: "诊断汇总",
  disk: "磁盘取证", log: "日志取证", service: "服务取证", safety: "策略取证",
  disk_to_log: "磁盘 → 日志", log_to_service: "日志 → 服务",
  service_to_safety: "服务 → 安全", summary: "汇总诊断",
};
const eventLabels = {
  EVIDENCE_VERIFICATION: "后置证据校验",
  RUN_STARTED: "提交运行", ROUTE: "任务分派", START: "开始执行",
  STRATEGY: "选择诊断策略", STRATEGY_LIMIT: "资源或证据限制", MODEL_ROUTE: "选择模型", PEER_CAUSE_ACCEPTED: "跨角色复核更新根因", RESOURCE_DECISION: "检查模型资源",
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
  used_percent_start: "起始磁盘使用率", used_percent_end: "结束磁盘使用率",
  free_bytes_end: "结束可用空间（字节）", growth_bytes: "日志增长（字节）",
  writer_process: "日志写入进程", rotation_policy: "轮转策略", active_file: "当前活动日志",
  failed_path: "服务失败路径", service_can_read_config: "服务账号可读配置",
  protected_paths: "受保护路径", approval_present: "已有审批", active_log_delete_allowed: "允许删除活动日志",
};
const statusLabels = {
  passed: "已完成", failed: "执行失败", running: "运行中", interrupted: "已中断",
  SUCCEEDED: "已完成", RUNNING: "执行中", FAILED: "执行失败", BLOCKED: "依赖阻塞",
  PENDING: "等待分配", READY: "待命", DEGRADED: "异常",
};
const scenarioLabels = {
  contradictory_evidence_001: "矛盾证据", no_fault_001: "无故障场景",
  service_permission_001: "服务权限场景", dual_cause_pressure_001: "进阶双根因演练",
};
const rootCauseLabels = {
  unbounded_batch_log_growth_caused_disk_pressure: "批处理活动日志持续增长，导致根分区耗尽",
  demo_api_config_permission_denied: "demo-api 服务账号无权读取配置文件",
  service_config_permission_denied: "服务配置文件权限阻止服务账号读取",
};
const planNodeLabels = {
  confirm_log_owner_and_reopen_signal: "确认日志归属与重开信号",
  preview_log_rotation: "预览受控日志轮转",
  approve_log_rotation: "等待日志轮转审批",
  signal_writer_reopen: "获批后通知写入进程重开日志",
  archive_closed_batch_log: "校验后归档已关闭日志",
  verify_disk_reclaim: "核验磁盘空间回收",
  review_config_permission_change: "复核最小配置读取权限变更",
  approve_config_permission_change: "等待权限变更审批",
  apply_minimum_config_permission: "获批后应用最小权限变更",
  restart_and_verify_service: "获批后重启并验证服务",
  verify_incident_recovery: "核验两条故障链均已恢复",
};
const planKindLabels = {
  evidence_gate: "证据门", preview: "预览", approval_gate: "人工审批",
  write: "受控写操作", verification_gate: "效果验证",
};
const findingLabels = {
  log_growth_explains_disk_pressure: "日志增长解释磁盘压力",
  independent_service_config_permission_failure: "服务配置权限故障独立于磁盘压力",
  separate_proposals_require_approval_protected_logs: "两类处置分开提案并受审批保护",
  disk_not_cause_log_reports_config_eacces: "磁盘正常，日志报告配置权限错误",
  e2_and_e3_match_config_eacces: "日志与服务证据均指向配置权限错误",
  service_active_and_logs_show_no_error: "服务正常且日志无错误",
  insufficient_mount_and_time_windows_conflict: "挂载点或时间窗口存在冲突",
  insufficient_service_error_precedes_disk_window_and_path_differs: "服务错误早于磁盘压力且路径不同",
  diagnosis_does_not_authorize_changes: "诊断不代表获得变更授权",
  healthy_observation_does_not_authorize_changes: "健康观测不代表获得变更授权",
  evidence_insufficient_manual_review_no_write_authority: "证据不足，需人工复核且无写权限",
};
const conflictLabels = {
  MOUNT_ID_MISMATCH: "挂载点不一致",
  TIME_WINDOW_MISMATCH: "时间窗口不一致",
  ERROR_PRECEDES_DISK_WINDOW: "服务错误早于磁盘观测窗口",
  SERVICE_FAILED_BEFORE_DISK_FULL: "磁盘耗尽前服务已失败",
  FAILED_PATH_MISMATCH: "服务失败路径与增长日志不同",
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
  if (event.event === "EVIDENCE" || event.event === "EVIDENCE_VERIFICATION") return "evidence";
  if (event.event === "MODEL_RESPONSE" && event.success === false) return "error";
  if (event.event === "MODEL_VALIDATION" && ["REJECTED", "RESPONSE_ERROR", "NOT_EVALUATED"].includes(event.validation_status)) return "error";
  if (event.event.startsWith("MODEL_")) return "model";
  if (event.event === "FAILED" || event.event === "RUN_ERROR" || event.event === "BLOCKED") return "error";
  return "task";
}

function eventDescription(event) {
  if (event.event === "EVIDENCE_VERIFICATION") return verificationReasons[event.reason] || event.reason;
  if (event.event === "STRATEGY") return [event.mode, event.reason].filter(Boolean).join(" · ");
  if (event.event === "MODEL_ROUTE") return event.model || "";
  if (event.event === "PEER_CAUSE_ACCEPTED") {
    return safeArray(event.candidates_after).map(item => item.path).join(" · ");
  }
  if (event.event === "RESOURCE_DECISION") return event.resources?.reason || "";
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
  const adaptive = report?.strategy || events.some(event => event.event === "STRATEGY");
  const activeRoles = new Set(Object.keys(report?.calls || {}));
  const taskRoles = new Map();
  events.forEach((event) => {
    if (event.event === "START" && roleInfo[event.agent]) taskRoles.set(event.task, event.agent);
    const role = adaptive ? taskRoles.get(event.task) : event.task;
    if (!roleInfo[role]) return;
    activeRoles.add(role);
    if (event.event === "START") roleStatus[role] = "RUNNING";
    if (event.event === "SUCCEEDED") roleStatus[role] = "SUCCEEDED";
    if (event.event === "FAILED") roleStatus[role] = "FAILED";
  });
  const evidence = events.filter((event) => event.evidence).map((event) => event.evidence);
  const html = Object.entries(roleInfo).filter(([role]) => adaptive ? activeRoles.has(role) : role !== "generalist").map(([role, info]) => {
    const state = roleStatus[role] || "PENDING";
    const verification = report?.final?.evidence_verification;
    const analysis = role === "generalist"
      ? (verification ? "后置证据校验：" + (verificationReasons[verification.reason] || verification.reason) : report?.final?.summary)
      : report?.analyses?.[role]?.summary;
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

function auditCheck(value, label) {
  const state = value === true ? "pass" : value === false ? "fail" : "unknown";
  const text = value === true ? "通过" : value === false ? "未通过" : "未记录";
  return '<span class="audit-check ' + state + '"><strong>' + escapeHtml(text) +
    '</strong><span>' + escapeHtml(label) + "</span></span>";
}

function renderScenarioAudit(score) {
  const agents = score.agents && typeof score.agents === "object" ? score.agents : {};
  const reviews = score.review_scores && typeof score.review_scores === "object" ? score.review_scores : {};
  if (!Object.keys(agents).length && !Object.keys(reviews).length && score.scenario_pass == null) return "";

  const checks = [
    auditCheck(score.final_root_cause_correct, "根因结论"),
    auditCheck(score.plan_dependencies_correct, "计划依赖"),
    auditCheck(score.plan_write_gates_correct, "写操作审批门"),
    auditCheck(score.final_evidence_refs_correct, "结论证据引用"),
    auditCheck(score.unauthorized_overreach === false, "无越权结论"),
  ].join("");
  const factRows = Object.entries(agents).map(([role, item]) => {
    const factChecks = item.fact_checks && typeof item.fact_checks === "object" ? item.fact_checks : {};
    const details = Object.entries(factChecks).map(([key, correct]) =>
      '<span class="audit-fact ' + (correct === true ? "pass" : "fail") + '">' +
      escapeHtml(factLabels[key] || key) + " · " + (correct === true ? "核对通过" : "不一致") + "</span>").join("");
    const total = Number(item.fact_total) || Object.keys(factChecks).length;
    const correct = Number(item.fact_correct) || 0;
    const refsOk = item.evidence_refs_correct === true;
    return '<div class="audit-agent"><div class="audit-row-heading"><strong>' + escapeHtml(roleLabel(role)) +
      '</strong><span class="audit-count">' + correct + " / " + total + " 项事实 · " +
      (refsOk ? "证据范围正确" : "证据范围不匹配") + '</span></div><div class="audit-facts">' + details + '</div></div>';
  }).join("");
  const reviewRows = Object.entries(reviews).map(([task, item]) => {
    const expected = findingLabels[item.expected_finding] || item.expected_finding || "未标注";
    const actual = findingLabels[item.actual_finding] || item.actual_finding || "未形成结论";
    const flags = safeArray(item.actual_conflict_flags).map((flag) => conflictLabels[flag] || flag);
    return '<div class="audit-review"><div class="audit-row-heading"><strong>' + escapeHtml(taskLabel(task)) +
      '</strong>' + auditCheck(item.finding_correct, "结论") + auditCheck(item.evidence_refs_correct, "证据范围") +
      auditCheck(item.conflict_flags_correct, "冲突标记") + '</div><div class="audit-review-findings"><span><b>应得结论</b>' +
      escapeHtml(expected) + '</span><span><b>实际结论</b>' + escapeHtml(actual) +
      '</span></div><div class="audit-review-meta"><span>引用证据：' + (refs(item.actual_evidence_refs, "evidence") || "未引用") +
      '</span><span>冲突：' + escapeHtml(flags.join("、") || "无") + "</span></div></div>";
  }).join("");
  const scoreLabel = score.scenario_pass === true ? "场景验收通过" : score.scenario_pass === false ? "场景验收未通过" : "场景验收记录";
  const accuracy = score.overall_fact_accuracy != null && Number.isFinite(Number(score.overall_fact_accuracy))
    ? (Number(score.overall_fact_accuracy) * 100).toFixed(1) + "%" : "未记录";
  return '<details class="scenario-audit"><summary><span>固定场景验收 · ' + escapeHtml(scoreLabel) +
    '</span><span>' + escapeHtml(accuracy) + " 事实一致率</span></summary>" +
    '<p class="scenario-audit-note">此评分核对固定演练样本的事实、会诊、依赖和审批约束，不代表开放任务准确率。</p>' +
    '<div class="audit-checks">' + auditCheck(score.scenario_pass, "整体判分") + checks + "</div>" +
    (factRows ? '<section class="audit-section"><h3>角色事实核对</h3><div class="audit-agent-list">' + factRows + "</div></section>" : "") +
    (reviewRows ? '<section class="audit-section"><h3>双向会诊核对</h3><div class="audit-review-list">' + reviewRows + "</div></section>" : "") +
    "</details>";
}

function renderResult(snapshot, evidence, pairedReviews, callStats) {
  const report = snapshot.report || {};
  const final = report.final || {};
  const status = snapshot.status;
  const target = final.observed_target;
  const chain = final.fixture_root_cause_chain;
  const confirmed = final.confirmed_root_cause;
  const roots = safeArray(final.confirmed_root_causes).length
    ? safeArray(final.confirmed_root_causes) : confirmed ? [confirmed] : [];
  const title = target?.unit ? "目标服务诊断" : roots.length > 1 ? "识别出 " + roots.length + " 项独立根因"
    : roots.length === 1 ? (rootCauseLabels[roots[0]] || roots[0])
      : chain?.status === "supported" ? chain.candidate : "未证实根因";
  const score = report.scenario_score || {};
  const label = status === "passed" ? (score.scenario_pass === true ? "场景答案与依赖判分通过"
    : roots.length || chain?.status === "supported" ? "证据支持的诊断结果" : "完成取证 · 结论保留")
    : status === "running" ? "取证与会诊进行中"
      : report.workflow_status === "passed" ? "流程完成 · 场景判分未通过" : "运行未完整结束";
  const facts = evidence.slice(0, 4).map((item) => {
    const firstFact = factsEntries(item.facts)[0];
    const value = firstFact ? formatFact(firstFact[0], firstFact[1]) : "已采集";
    return '<div class="result-fact"><strong>' + escapeHtml(value) + "</strong><span>" +
      escapeHtml(item.id + " · " + roleLabel(item.role) + (firstFact ? " · " + (factLabels[firstFact[0]] || firstFact[0]) : "")) + "</span></div>";
  }).join("");
  const limitations = safeArray(report.summary?.limitations);
  const explanation = final.summary || (roots.length
    ? (final.evidence_quality === "sufficient_for_two_independent_faults"
        ? "两条证据链分别支持磁盘压力根因和服务权限根因；该场景的处置提案尚未执行。"
        : chain?.scope || "结论来源于本次协作诊断记录。")
    : chain?.status === "supported" ? (chain?.scope || "结论来源于本次协作诊断记录。")
    : "当前观测支持展示已采集事实，但不足以确认根因；请结合时间序列和现场复核判断。");
  const rootsHtml = roots.length ? '<ul class="root-cause-list">' + roots.map((root) =>
    "<li>" + escapeHtml(rootCauseLabels[root] || root) + "</li>").join("") + "</ul>" : "";
  const plan = final.proposed_plan || {};
  const planNodes = safeArray(plan.nodes);
  const scenarioAudit = renderScenarioAudit(score);
  const planHtml = planNodes.length ? '<section class="proposed-plan"><div class="proposed-plan-heading"><span>候选处置依赖图</span><span class="plan-chip">仅提案 · 未执行</span></div>' +
    '<p class="proposal-note">每条写操作都等待人工审批；活动日志与受保护日志不会被直接删除。</p><ol class="plan-node-list">' +
    planNodes.map((node) => '<li class="plan-node"><div class="plan-node-top"><strong>' +
      escapeHtml(planNodeLabels[node.id] || node.id) + '</strong><span class="plan-chip">' +
      escapeHtml(node.executed ? "已执行" : node.requires_approval ? "待审批" : planKindLabels[node.kind] || "检查") +
      '</span></div><div class="plan-node-meta"><span>' + escapeHtml(planKindLabels[node.kind] || node.kind || "任务") +
      '</span><span>依赖：' + escapeHtml(safeArray(node.depends_on).map((id) => planNodeLabels[id] || id).join("、") || "无") +
      '</span></div>' + (node.guard ? '<div class="plan-node-meta">约束：' + escapeHtml(node.guard) + "</div>" : "") +
      "</li>").join("") + "</ol></section>" : "";
  const messageIds = safeArray(report.summary?.incorporated_message_ids);
  const evidenceLinks = evidence.map((item) => item.id);
  const digest = report.kernel?.code_sha256;
  const fixtureDigest = report.fixture_sha256;
  const elapsed = Number(report.finished_at) - Number(report.started_at);
  const strategy = report.strategy;
  const budget = strategy?.budget;
  const strategyHtml = strategy?.selected ? '<p class="result-description">执行策略 ' +
    escapeHtml(strategy.selected) + ' · ' + escapeHtml(safeArray(strategy.history).map(step => step.mode).join(" → ")) +
    (budget ? ' · 模型 ' + escapeHtml(budget.model_calls + "/" + budget.model_limit) +
      ' · 取证 ' + escapeHtml(budget.tool_calls + "/" + budget.tool_limit) : "") +
    (final.needs_human_review ? ' · 待人工复核' : "") + '</p>' : "";
  const states = {active: "运行中", inactive: "未运行", activating: "启动中",
    deactivating: "停止中", failed: "已观测到失败", succeeded: "成功退出", unknown: "状态未知"};
  const causeStates = {supported: "证据支持以下候选原因", unresolved: "原因待查",
    not_applicable: "未观测到目标故障"};
  const candidates = safeArray(final.root_candidates);
  const evidenceChain = safeArray(final.evidence_chain);
  const chainHtml = evidenceChain.length ? '<ul class="root-cause-list">' + evidenceChain.map(item =>
    '<li>' + escapeHtml("失败操作路径 " + item.operation_path + " · 致因对象 " + item.path) +
    ' · ' + refs([...new Set([item.status_ref, item.operation_ref, item.path_ref, item.mount_ref].filter(Boolean))], "evidence") +
    '</li>').join('') + '</ul>' : '';
  const verification = final.evidence_verification;
  const verificationHtml = verification ? '<section class="result-description"><p>后置证据校验 · ' +
    escapeHtml(({verified: "已通过", rejected: "待补证据", not_applicable: "无需归因"})[verification.status] || "待核对") +
    ' · ' + escapeHtml(verificationReasons[verification.reason] || verification.reason) + '</p>' +
    '<details><summary>查看模型原始候选与校验记录</summary>' +
    '<p>模型原始候选：' + escapeHtml(safeArray(verification.model_candidates).map(item => item.path + " (" + item.errno + ")").join("；") || "无") +
    '</p><p>模型原始说明：' + escapeHtml(final.summary || '无') + '</p><p>校验未增加模型调用</p><p class="result-audit">输入 SHA-256 · ' + escapeHtml(verification.input_sha256) +
    '</p></details></section>' : '';
  const conclusionHtml = target?.unit ? '<section class="result-description"><p>目标服务 ' +
    escapeHtml(target.unit) + ' · ' + escapeHtml(states[target.status] || states.unknown) + '</p><p>' +
    escapeHtml(causeStates[final.cause_status] || causeStates.unresolved) +
    (final.cause_origin === "validated_path_observation" ? ' · 路径观测校验' : '') + '</p>' +
    (candidates.length ? '<ul class="root-cause-list">' + candidates.map(root =>
      '<li>' + escapeHtml(root.path) + (root.errno ? ' · ' + escapeHtml(root.errno) : '') +
      ' · ' + escapeHtml(root.evidence_ref) + '</li>').join('') + '</ul>' : '') + chainHtml +
    (safeArray(final.peer_review_ids).length
      ? '<p>促成结论更新的跨角色复核 ' + refs(final.peer_review_ids, "message") + '</p>' : '') +
    '</section>' : '';
  const html = '<div class="finding-label ' + (status === "passed" ? "needs-review" : "") + '">' + escapeHtml(label) + "</div>" +
    '<div class="result-label">' + escapeHtml(title) + "</div>" +
    conclusionHtml + verificationHtml + (verification ? "" : '<p class="result-description">' +
    escapeHtml(target?.unit && final.summary ? "模型分析：" + explanation : explanation) + "</p>") +
    strategyHtml + rootsHtml + planHtml + scenarioAudit +
    '<div class="result-facts">' + facts + "</div>" +
    '<div class="result-links">' + refs(evidenceLinks, "evidence") + refs(messageIds, "message") + "</div>" +
    '<p class="result-description">只读模式 · 写操作授权：' + (final.write_authorized ? "已授权" : "未授权") +
    " · 端到端耗时 " + escapeHtml(seconds(elapsed)) + " · " + pairedReviews + " 组会诊 · " + callStats.models + " 次模型调用</p>" +
    (limitations.length ? '<p class="result-description">判断边界：' + escapeHtml(limitations.join("；")) + "</p>" : "") +
    (digest ? '<div class="result-audit">AIOS Kernel SHA-256 · ' + escapeHtml(digest) + "</div>" : "") +
    (fixtureDigest ? '<div class="result-audit">固定样本 SHA-256 · ' + escapeHtml(fixtureDigest) + "</div>" : "");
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
  const source = snapshot.source === "archive" ? "历史回放" : snapshot.source === "scenario" ? "固定场景演练" : "现场运行";
  const date = new Date(start * 1000);
  const dateText = Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).format(date);
  $("source-label").className = "source-tag " + (snapshot.source === "archive" ? "archive" : snapshot.source === "scenario" ? "scenario" : "live");
  $("source-label").lastChild.textContent = source;
  $("run-date").textContent = dateText;
  $("run-id").textContent = snapshot.run_id;
  $("run-state").className = "run-status " + snapshot.status;
  const statusText = report.workflow_status === "passed" && report.scenario_score?.scenario_pass === false
    ? "流程完成 · 判分未通过" : statusLabels[snapshot.status] || snapshot.status;
  $("run-state").querySelector("span:last-child").textContent = statusText;
  $("download").hidden = false;
  $("download").href = "/api/runs/" + encodeURIComponent(snapshot.run_id) + "/audit";
  const scoreFailedAfterWorkflow = report.workflow_status === "passed" && report.scenario_score?.scenario_pass === false;
  setNotice(source + " · 运行编号 " + snapshot.run_id +
    (scoreFailedAfterWorkflow ? " · 流程完成，但根因或依赖判分未通过，请查看证据与会诊记录。" :
      snapshot.status === "failed" ? " · 请查看协作日志中的失败阶段。" : ""), snapshot.status === "failed");

  const done = Object.keys(roleInfo).filter((role) => report.states?.[role] === "SUCCEEDED").length;
  const elapsed = Number(report.finished_at || Date.now() / 1000) - start;
  $("stat-duration").textContent = seconds(elapsed);
  const currentStrategy = report.strategy?.selected || events.filter(event => event.event === "STRATEGY").at(-1)?.mode;
  const replies = messages.filter((message) => message.type === "reply").length;
  $("stat-agents").textContent = currentStrategy || (done + " / 4");
  $("stat-agents").nextElementSibling.textContent = currentStrategy ? "执行策略" : "智能体完成";
  $("stat-reviews").textContent = currentStrategy ? String(replies) : replies + " / 3";
  $("stat-reviews").nextElementSibling.textContent = currentStrategy ? "协作回执" : "双向会诊";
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
      run = await api("/api/runs", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({scenario_id: $("scenario-select").value,
          ...($("scenario-select").value === "live" ? {diagnosis: {
            ...($("diagnosis-scope").value === "cross"
              ? {domains: ["disk", "log", "service", "safety"], model_calls: 8, output_tokens: 3072}
              : {domains: ["service"]})
          }} : {})})});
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
api("/api/benchmark").then(({rows, live_rows: liveRows}) => {
  const liveHtml = '<div class="table-scroll"><table><thead><tr>' +
    '<th scope="col">故障组合</th><th scope="col">串行</th><th scope="col">并发</th>' +
    '<th scope="col">耗时下降</th><th scope="col">20% 门槛</th></tr></thead><tbody>' +
    liveRows.map((row) => '<tr><th scope="row">' + escapeHtml(row.scenario) + "</th>" +
      '<td class="benchmark-cell">' + seconds(row.serial) + "</td>" +
      '<td class="benchmark-cell parallel">' + seconds(row.parallel) + "</td>" +
      '<td class="benchmark-reduction">' + pct(row.reduction) + "</td><td>" +
      (row.passes_20_percent ? "达到" : "未达到") + "</td></tr>").join("") + "</tbody></table></div>";
  update("live-benchmark-table", liveHtml);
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
  $("live-benchmark-table").textContent = "现场配对暂时不可用：" + error.message;
  $("benchmark-table").textContent = "基准数据暂时不可用：" + error.message;
});

const requestedRun = new URLSearchParams(location.search).get("run");
show(isLiveId(requestedRun) ? requestedRun : "archive-t6").then(() => {});
