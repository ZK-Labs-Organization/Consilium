const $ = (id) => document.getElementById(id);
const roles = {disk: "磁盘", log: "日志", service: "服务", safety: "安全"};
const tasks = {disk: "磁盘取证", log: "日志取证", service: "服务取证", safety: "策略取证",
  disk_to_log: "磁盘 ↔ 日志", log_to_service: "日志 ↔ 服务", service_to_safety: "服务 ↔ 安全", summary: "汇总诊断"};
const statuses = {PENDING: "待执行", RUNNING: "运行中", SUCCEEDED: "完成", FAILED: "失败", BLOCKED: "依赖阻断",
  passed: "运行完成", failed: "运行失败", running: "运行中", interrupted: "运行中断"};
const kinds = {ROUTE: "任务分派", START: "任务启动", SUCCEEDED: "任务完成", FAILED: "任务失败",
  BLOCKED: "依赖阻断", EVIDENCE: "取得证据", MESSAGE: "会诊消息", RUN_STARTED: "提交运行", RUN_ERROR: "运行失败"};
const validations = {VALID: "输出校验通过", REJECTED: "输出校验拒绝", PENDING: "等待校验",
  NOT_EVALUATED: "请求失败", RESPONSE_ERROR: "响应异常"};
const observations = {root_used_percent:"根分区使用率", fixture_mount_used_percent:"测试挂载点使用率",
  lines_analyzed:"分析行数", anomaly_count:"异常条目", diagnosis_mode:"诊断模式", failed_units:"失败服务数",
  write_enabled:"允许写入", available_tools:"可用工具数"};
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (symbol) =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[symbol]);
const label = (key) => roles[key] ?? tasks[key] ?? key ?? "";
const refs = (ids = [], prefix = "evidence") => ids.length
  ? `<div class="refs">${ids.map(id => `<a href="#${prefix}-${escape(id)}">${escape(id)}</a>`).join("")}</div>` : "";
const when = (seconds, start) => !Number.isFinite(seconds) || !Number.isFinite(start)
  ? "" : `+${Math.max(0, seconds - start).toFixed(3)}s`;
const seconds = (value) => Number.isFinite(value) ? `${value.toFixed(2)} 秒` : "—";
let selection = 0;
let starting = false;
const liveRun = /^[a-f0-9]{32}$/;

function update(id, html) {
  const target = $(id);
  if (target.dataset.render === html) return;
  const open = new Set([...target.querySelectorAll("details[open]")].map(item => item.id));
  target.innerHTML = html;
  for (const item of target.querySelectorAll("details")) {
    if (open.has(item.id)) item.open = true;
  }
  target.dataset.render = html;
}

function notice(text, error = false) {
  $("notice").textContent = text;
  $("notice").dataset.error = String(error);
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : `请求失败 (${response.status})`);
    error.active = data.detail?.active_run_id;
    error.status = response.status;
    throw error;
  }
  return data;
}

function eventDetails(event) {
  if (event.event === "ROUTE") {
    if (!event.capability) return "前置任务均完成，由应用层汇总";
    const candidate = event.candidates?.find(row => row.agent_id === event.selected);
    const matched = candidate ? ` · 能力匹配且空闲，已完成 ${candidate.completed_tasks} 个任务` : "";
    return `能力 ${event.capability} · 分配给 ${event.selected || "—"}${matched}`;
  }
  if (event.event === "START" || event.event === "BLOCKED") {
    return event.dependencies?.length ? `依赖 ${event.dependencies.map(label).join("、")}` : "无前置依赖";
  }
  if (event.evidence) return `${event.evidence.id} · ${label(event.evidence.role)}观测`;
  if (event.message) return `${label(event.message.from_role)} → ${label(event.message.to_role)} · ${event.message.type === "question" ? "提问" : "回复"}`;
  return event.error || "";
}

function render(snapshot) {
  const {report, events, status, source, run_id: id} = snapshot;
  const origin = source === "archive" ? "历史回放 · 2026-11-07" : "现场运行";
  notice(`${origin} · 运行编号 ${id}${status === "failed" ? " · 请查看协作日志中的失败阶段" : ""}`, status === "failed");
  $("run-state").textContent = statuses[status];
  $("run-state").className = `pill ${status}`;
  $("download").hidden = false;
  $("download").href = `/api/runs/${id}/audit`;
  const state = {};
  for (const event of events) {
    const next = {START:"RUNNING", SUCCEEDED:"SUCCEEDED", FAILED:"FAILED", BLOCKED:"BLOCKED"}[event.event];
    if (next && event.task) state[event.task] = next;
  }
  const evidence = events.flatMap(event => event.evidence ? [event.evidence] : []);
  const messages = events.flatMap(event => event.message ? [event.message] : []);
  update("roles", Object.entries(roles).map(([role, name]) => {
    const current = state[role] ?? "PENDING";
    const item = evidence.find(row => row.role === role);
    const analysis = report?.analyses?.[role]?.summary;
    return `<article class="role"><div><h3>${name} Agent</h3><span class="pill ${current}">${statuses[current]}</span></div>
      <p>${escape(analysis ?? (item ? `已取得 ${item.id}，等待协作结果` : tasks[role]))}</p>${refs(item ? [item.id] : [])}</article>`;
  }).join(""));
  $("event-count").textContent = `${events.length} 条事件`;
  $("message-count").textContent = `${new Set(messages.filter(m => m.reply_to).map(m => m.reply_to)).size}/3 组会诊`;
  const started = report?.started_at ?? events[0]?.time;
  update("timeline", events.map(event => `<li id="event-${event.seq}"><time>${when(event.time, started)}</time>
    <div><strong data-kind="${escape(event.event)}">${escape(kinds[event.event] ?? event.event)}${event.task ? ` · ${escape(label(event.task))}` : ""}</strong>
    <p class="muted">${escape(eventDetails(event))}</p>${refs(event.evidence ? [event.evidence.id] : (event.evidence_refs ?? event.message?.evidence_refs))}
    ${event.message ? refs([event.message.message_id], "message") : ""}</div></li>`).join(""));
  update("messages", messages.map(message => `<details id="message-${escape(message.message_id)}">
     <summary>${escape(label(message.from_role))} → ${escape(label(message.to_role))} · ${message.type === "question" ? "提问" : "回复"}</summary>
     <p class="mono">${escape(message.message_id)}</p>${message.question ? `<p>${escape(message.question)}</p>` : ""}
     <p>${escape(message.summary)}</p>${refs(message.evidence_refs)}${message.reply_to ? refs([message.reply_to], "message") : ""}</details>`).join("")
    || '<p class="muted">等待会诊消息。</p>');
  update("evidence", evidence.map(item => `<details id="evidence-${escape(item.id)}">
     <summary>${escape(item.id)} · ${escape(label(item.role))}取证</summary>
     <p class="muted">${escape(item.source_scope)} · 收集耗时 ${seconds(item.collected_until - item.collected_from)}</p>
     <dl class="fact-grid">${Object.entries(item.facts ?? {}).map(([key, value]) => `<dt>${escape(observations[key] ?? key)}</dt><dd>${escape(value === true ? "是" : value === false ? "否" : value)}</dd>`).join("")}</dl>
     <p class="mono">SHA-256 ${escape(item.raw_sha256)}</p></details>`).join("")
    || '<p class="muted">等待取证。</p>');
  function callLine(call, type) {
    return `<li>${escape(label(call.task_id))} · ${escape(type)} · ${escape(call.validation_status ? (validations[call.validation_status] ?? call.validation_status) : call.success ? "成功" : "失败")} · ${seconds(call.finished_at - call.started_at)}
      ${refs(call.evidence_refs)}</li>`;
  }
  update("calls", Object.entries(report?.calls ?? {}).map(([role, call]) => `<details id="calls-${escape(role)}">
    <summary>${escape(label(role))} · ${call.tools.length} 次工具 / ${call.models.length} 次模型</summary>
    <p class="mono">${escape(call.agent_id)}</p><ul class="call-list">${call.tools.map(row => callLine(row, row.action)).join("")}${call.models.map(row => callLine(row, row.phase)).join("")}</ul></details>`).join("")
    || '<p class="muted">运行结束后显示各调用耗时与校验状态。</p>');
  const final = report?.final;
  const elapsed = seconds(report?.finished_at - report?.started_at);
  const finalText = status === "passed" ? (final?.confirmed_root_cause ?? "未确认根因")
    : status === "running" ? "等待取证与会诊完成" : "本次运行没有生成完整结论";
  const details = final?.fixture_root_cause_chain;
  update("result", `<p class="result-label">${escape(finalText)}</p><p class="muted">工作流耗时 ${elapsed}${report?.workers ? ` · ${report.workers} 路工作线程` : ""}</p>
    ${status === "passed" ? `<p>${final?.confirmed_root_cause ? "已汇总取证与会诊结果。" : "已汇总取证与会诊结果，根因仍需人工复核。"}</p>
    ${refs(evidence.map(item => item.id).sort())}${refs(report?.summary?.incorporated_message_ids, "message")}` : ""}
    ${details ? `<p>${escape(details.candidate)} · ${escape(details.status)}</p>${refs(details.evidence_refs)}` : ""}
    ${report?.kernel?.code_sha256 ? `<p class="mono">Kernel SHA-256 ${escape(report.kernel.code_sha256)}</p>` : ""}`);
}

async function show(id) {
  const current = ++selection;
  for (;;) {
    if (selection !== current) return;
    try {
      const snapshot = await api(`/api/runs/${id}`);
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
      notice(error.message, true);
      if (!liveRun.test(id) || error.status === 404) return;
    }
    await new Promise(resolve => setTimeout(resolve, 850));
  }
}

$("replay").addEventListener("click", () => show("archive-t6"));
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#"]');
  if (!link) return;
  const target = $(link.hash.slice(1));
  if (target instanceof HTMLDetailsElement) target.open = true;
});
$("start").addEventListener("click", async () => {
  if (starting) return;
  starting = true;
  $("start").disabled = true;
  try {
    let run;
    try {
      run = await api("/api/runs", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    } catch (error) {
      if (!error.active) throw error;
      run = {run_id: error.active};
    }
    void show(run.run_id);
  } catch (error) {
    notice(error.message, true);
  } finally {
    starting = false;
    $("start").disabled = false;
  }
});

const scenarios = {contradictory_evidence_001:"矛盾证据", no_fault_001:"无故障", service_permission_001:"服务权限"};
const percent = (value) => `${(100 * value).toFixed(2)}%`;
api("/api/benchmark").then(({rows}) => update("benchmark", `<div class="table-scroll"><table>
  <thead><tr><th scope="col">场景</th><th scope="col">四 Agent 串行</th><th scope="col">四 Agent 并发</th><th scope="col">耗时下降</th><th scope="col">95% 区间</th><th scope="col">配对轮次</th></tr></thead>
  <tbody>${rows.map(row => `<tr><th scope="row">${escape(scenarios[row.scenario] ?? row.scenario)}</th><td>${seconds(row.serial)}</td><td>${seconds(row.parallel)}</td><td>${percent(row.reduction)}</td><td>${row.ci95.map(percent).join(" – ")}</td><td>${row.pairs}</td></tr>`).join("")}</tbody></table></div>`))
  .catch(error => { $("benchmark").textContent = error.message; });
const requestedRun = new URLSearchParams(location.search).get("run");
void show(liveRun.test(requestedRun ?? "") ? requestedRun : "archive-t6");
