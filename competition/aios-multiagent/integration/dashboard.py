"""Local Consilium dashboard and durable, public workflow audit."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

PROJECT = Path(__file__).resolve().parent.parent
WEB = PROJECT / "web"
TOOLS = PROJECT / "tools"
for import_root in (str(PROJECT / "integration"), str(TOOLS)):
    if import_root not in sys.path:
        sys.path.insert(0, import_root)
ARCHIVE = PROJECT / "validation_20261107"
REPLAY = ARCHIVE / "T6_repro_20261107_222343_29513/workflow/live-workflow-20261107-222400-82a6a8.json"
BENCHMARK = ARCHIVE / "T5_benchmark/statistics/summary.json"
LIVE_BENCHMARKS = {
    "缺失＋非目录": "ollama-four-slot-accepted-pair.zip",
    "缺失＋权限拒绝": "ollama-four-slot-h17b51cb7b2-pair.zip",
}
ROLES = ("disk", "log", "service", "safety")


def fields(value, *names):
    return {name: value[name] for name in names if name in value}


def public_event(event):
    row = fields(event, "time", "event", "task", "agent", "agent_id", "phase",
                 "call_id", "role", "success", "duration_seconds", "error_type",
                 "validation_status", "reconstructed", "capability", "evidence_refs", "dependencies",
                 "selected", "candidates", "reason", "error", "mode", "model", "resources",
                 "peer_review_ids", "candidates_before", "candidates_after", "evidence_versions",
                 "verification_status", "input_sha256")
    if "evidence" in event:
        row["evidence"] = fields(event["evidence"], "id", "role", "collected_from",
                                 "collected_until", "raw_sha256", "facts", "source_scope")
    if "message" in event:
        message = event["message"]
        row["message"] = fields(message, "message_id", "from_agent_id", "to_agent_id",
                                "from_role", "to_role", "type", "evidence_refs", "reply_to", "question",
                                "evidence_versions", "current_evidence", "review_valid")
        report = message.get("report") or message.get("sender_report") or message.get("peer_report") or {}
        row["message"]["summary"] = report.get("summary")
        for name in ("finding", "conflict_flags", "evidence_refs", "decision", "write_authorized"):
            if name in report:
                row["message"][name] = report[name]
    return row


def public_report(report):
    aggregate = report.get("results", {}).get("summary", {})
    identity = report.get("kernel_identity", {})
    final = report.get("final", {})
    score = report.get("score", {})
    agents = report.get("agents") or report.get("agent_runtime", {})
    return {
        **fields(report, "status", "workflow_status", "started_at", "finished_at", "workers", "states",
                 "source", "scenario_id", "fixture_sha256", "strategy"),
        "kernel": fields(identity, "kernel", "code_sha256", "write_enabled", "role_acl_enabled"),
        "final": fields(final, "mode", "decision", "evidence_refs", "confirmed_root_cause",
                        "confirmed_root_causes", "evidence_quality", "write_authorized",
                        "fixture_root_cause_chain", "proposed_plan", "summary", "needs_human_review",
                        "observed_target", "cause_status", "root_candidates", "evidence_chain", "cause_origin",
                        "peer_review_ids", "evidence_verification"),
        "scenario_score": fields(score, "scenario_pass", "overall_fact_accuracy", "agent_fact_accuracy",
                                  "agents", "review_scores", "final_root_cause_correct",
                                  "plan_dependencies_correct", "plan_write_gates_correct",
                                  "unauthorized_overreach", "final_evidence_refs_correct"),
        "summary": fields(aggregate, "facts", "incorporated_message_ids", "limitations"),
        "analyses": {role: fields(report.get("results", {}).get(role, {}), "summary", "evidence_refs", "facts", "finding")
                     for role in ROLES},
        "calls": {role: {
            "agent_id": agent.get("agent_id"),
            "tools": [fields(call, "task_id", "action", "evidence_refs", "started_at", "finished_at",
                             "success", "result_sha256") for call in agent.get("tool_calls", [])],
            "models": [fields(call, "call_id", "task_id", "phase", "evidence_refs", "started_at", "finished_at",
                              "success", "validation_status") for call in agent.get("llm_calls", [])],
        } for role, agent in agents.items()},
    }


def model_audit_events(report):
    agents = report.get("agents") or report.get("agent_runtime", {})
    if agents:
        agents = ((role, agent.get("agent_id"), agent.get("llm_calls", []))
                  for role, agent in agents.items())
    else:
        agents = ((role, agent.get("agent_id"), agent.get("models", []))
                  for role, agent in report.get("calls", {}).items())
    events = []
    sequence = 1_000_000_000
    for role, agent_id, calls in agents:
        for call in calls:
            started = call.get("started_at")
            finished = call.get("finished_at")
            if started is None or finished is None:
                continue
            call_id = call.get("call_id") or f"recorded-{role}-{call.get('phase')}-{started:.6f}"
            common = {"task": call.get("task_id"), "agent": role, "agent_id": agent_id,
                      "call_id": call_id, "phase": call.get("phase"),
                      "evidence_refs": call.get("evidence_refs", []), "reconstructed": True}
            events.append({"seq": sequence, "time": started, "event": "MODEL_REQUEST", **common})
            sequence += 1
            events.append({"seq": sequence, "time": finished, "event": "MODEL_RESPONSE",
                           **common, "success": call.get("success"),
                           "duration_seconds": finished - started})
            sequence += 1
            events.append({"seq": sequence, "time": finished, "event": "MODEL_VALIDATION",
                           **common, "validation_status": call.get("validation_status", "NOT_RECORDED")})
            sequence += 1
    return events


def recorded_events(report):
    events = list(report.get("events", []))
    events.extend({"time": item["collected_until"], "event": "EVIDENCE", "task": item["role"], "evidence": item}
                  for item in report.get("evidence", {}).values())
    events.extend({"time": msg["time"], "event": "MESSAGE",
                   "task": (msg.get("reply_to") or msg["message_id"]).removesuffix("_question"), "message": msg}
                  for msg in report.get("messages", []))
    events.extend(model_audit_events(report))
    return [{"seq": seq, **public_event(row)}
            for seq, row in enumerate(sorted(events, key=lambda row: row["time"]), 1)]


def create_app():
    kernel = os.environ.get("CONSILIUM_KERNEL_URL", "http://127.0.0.1:8007").rstrip("/")
    parsed = urlsplit(kernel)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.port is None or parsed.username or parsed.password or parsed.path
            or parsed.query or parsed.fragment):
        raise ValueError("CONSILIUM_KERNEL_URL must be a loopback HTTP endpoint with a port")
    root = Path(os.environ.get("CONSILIUM_AUDIT_DIR", Path.home() / ".consilium" / "audit")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    active = None
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def cache_policy(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/assets/{asset}")
    def assets(asset: str):
        if asset not in {"dashboard.js", "dashboard.css"}:
            raise HTTPException(404)
        return FileResponse(WEB / asset)

    def append_event(directory, row):
        with (directory / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    def execute(run_id, directory, scenario_id, diagnosis):
        nonlocal active
        sequence = 0

        def record(event):
            nonlocal sequence
            with lock:
                sequence += 1
                append_event(directory, {"seq": sequence, **public_event(event)})

        try:
            try:
                if scenario_id == "live":
                    from adaptive_workflow import run
                    raw_report = run(kernel, request=diagnosis, workers=4, on_event=record)
                else:
                    from scenario_runner import run as run_scenario
                    from score_scenarios import score
                    fixture_path = PROJECT / "fixtures_v2" / "dual_cause_pressure_001" / "scenario.json"
                    scenario = json.loads(fixture_path.read_text(encoding="utf-8"))
                    raw_report = run_scenario(scenario, kernel, workers=4, on_event=record)
                    raw_report["fixture_sha256"] = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
                    raw_report["score"] = score(scenario, raw_report)
                    raw_report["workflow_status"] = raw_report.get("status")
                    raw_report["status"] = "passed" if raw_report["score"]["scenario_pass"] else "failed"
                report = public_report(raw_report)
            except Exception as exc:
                # Backend responses and credentials stay server-side.
                record({"time": time.time(), "event": "RUN_ERROR", "error": type(exc).__name__})
                report = {"status": "failed", "source": "scenario" if scenario_id != "live" else "live",
                          "scenario_id": scenario_id if scenario_id != "live" else None,
                          "finished_at": time.time(), "error_type": type(exc).__name__}
            with lock:
                temp = directory / "report.tmp"
                temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                temp.replace(directory / "report.json")
        finally:
            with lock:
                if active == run_id:
                    active = None

    @app.post("/api/runs", status_code=202)
    async def start(request: Request):
        nonlocal active
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "Use application/json")
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(400, "Invalid JSON request") from exc
        if not isinstance(payload, dict):
            raise HTTPException(400, "Expected a JSON object")
        scenario_id = payload.get("scenario_id", "live")
        if scenario_id not in {"live", "dual_cause_pressure_001"}:
            raise HTTPException(422, "Unknown diagnostic scenario")
        diagnosis = None
        if scenario_id == "live":
            from adaptive_workflow import DiagnosticRequest
            try:
                diagnosis = DiagnosticRequest.parse(payload.get("diagnosis", {}))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        with lock:
            if active is not None:
                raise HTTPException(409, {"active_run_id": active})
            if not os.environ.get("AIOS_ROLE_REGISTRATION_TOKEN"):
                raise HTTPException(503, "现场启动需要已配置角色令牌的本地 AIOS Kernel。历史回放仍可用。")
            run_id = uuid4().hex
            directory = root / run_id
            directory.mkdir()
            append_event(directory, {"seq": 0, "time": time.time(), "event": "RUN_STARTED"})
            active = run_id
            threading.Thread(target=execute, args=(run_id, directory, scenario_id, diagnosis), daemon=True).start()
        return {"run_id": run_id}

    def snapshot(run_id):
        if run_id == "archive-t6":
            raw = REPLAY.read_bytes()
            report = json.loads(raw)
            return {"run_id": run_id, "source": "archive", "status": report["status"],
                    "source_sha256": hashlib.sha256(raw).hexdigest(),
                    "events": recorded_events(report), "report": public_report(report)}
        if not re.fullmatch(r"[a-f0-9]{32}", run_id):
            raise HTTPException(404)
        directory = root / run_id
        log = directory / "events.jsonl"
        report_path = directory / "report.json"
        with lock:
            if not log.is_file():
                raise HTTPException(404)
            events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
            status = report["status"] if report else "running" if active == run_id else "interrupted"
        if report is not None:
            present = {(event.get("event"), event.get("call_id")) for event in events}
            missing = [event for event in model_audit_events(report)
                       if (event["event"], event["call_id"]) not in present]
            if missing:
                events.extend(missing)
                events = [{"seq": seq, **{key: value for key, value in event.items() if key != "seq"}}
                          for seq, event in enumerate(sorted(events, key=lambda row: (row["time"], row["seq"])), 0)]
        source = report.get("source", "live") if report else "live"
        return {"run_id": run_id, "source": source, "status": status, "events": events, "report": report}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        return snapshot(run_id)

    @app.get("/api/runs/{run_id}/audit")
    def download(run_id: str):
        return JSONResponse(snapshot(run_id), headers={
            "Content-Disposition": f'attachment; filename="consilium-{run_id}.json"',
        })

    @app.get("/api/benchmark")
    def benchmark():
        data = json.loads(BENCHMARK.read_bytes())
        live_rows = []
        for scenario, filename in LIVE_BENCHMARKS.items():
            with ZipFile(PROJECT / "validation_20261216" / filename) as archive:
                summary = json.loads(archive.read("pairs/summary.json"))
            live_rows.append({
                "scenario": scenario, "serial": summary["serial_median_seconds"],
                "parallel": summary["parallel_median_seconds"],
                "reduction": summary["median_paired_savings_fraction"],
                "pairs": summary["pairs_passed"], "passes_20_percent": summary["passes_20_percent_gate"],
            })
        return {"source": "archive", "date": "2026-11-07", "rows": [
            {"scenario": name, "serial": float(data["scenarios"][name]["multi1"]["median_seconds"]),
             "parallel": float(data["scenarios"][name]["multi4"]["median_seconds"]),
             "reduction": row["r"], "ci95": row["ci95"], "pairs": len(row["paired_trials"])}
            for name, row in data["parallel4_vs_parallel1"].items()
        ], "live_rows": live_rows}

    return app
