"""Local Consilium dashboard and durable, public workflow audit."""
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

PROJECT = Path(__file__).resolve().parent.parent
WEB = PROJECT / "web"
ARCHIVE = PROJECT / "validation_20261107"
REPLAY = ARCHIVE / "T6_repro_20261107_222343_29513/workflow/live-workflow-20261107-222400-82a6a8.json"
BENCHMARK = ARCHIVE / "T5_benchmark/statistics/summary.json"
ROLES = ("disk", "log", "service", "safety")


def fields(value, *names):
    return {name: value[name] for name in names if name in value}


def public_event(event):
    row = fields(event, "time", "event", "task", "agent", "agent_id", "phase",
                 "call_id", "role", "success", "duration_seconds", "error_type",
                 "validation_status", "reconstructed", "capability", "evidence_refs", "dependencies",
                 "selected", "candidates", "reason", "error")
    if "evidence" in event:
        row["evidence"] = fields(event["evidence"], "id", "role", "collected_from",
                                 "collected_until", "raw_sha256", "facts", "source_scope")
    if "message" in event:
        message = event["message"]
        row["message"] = fields(message, "message_id", "from_agent_id", "to_agent_id",
                                "from_role", "to_role", "type", "evidence_refs", "reply_to", "question")
        report = message.get("report") or message.get("sender_report") or {}
        row["message"]["summary"] = report.get("summary")
    return row


def public_report(report):
    aggregate = report.get("results", {}).get("summary", {})
    identity = report.get("kernel_identity", {})
    return {
        **fields(report, "status", "started_at", "finished_at", "workers", "states"),
        "kernel": fields(identity, "kernel", "code_sha256", "write_enabled", "role_acl_enabled"),
        "final": fields(report.get("final", {}), "mode", "confirmed_root_cause", "write_authorized",
                        "fixture_root_cause_chain"),
        "summary": fields(aggregate, "facts", "incorporated_message_ids", "limitations"),
        "analyses": {role: fields(report.get("results", {}).get(role, {}), "summary", "evidence_refs")
                     for role in ROLES},
        "calls": {role: {
            "agent_id": agent.get("agent_id"),
            "tools": [fields(call, "task_id", "action", "evidence_refs", "started_at", "finished_at",
                             "success", "result_sha256") for call in agent.get("tool_calls", [])],
            "models": [fields(call, "call_id", "task_id", "phase", "evidence_refs", "started_at", "finished_at",
                              "success", "validation_status") for call in agent.get("llm_calls", [])],
        } for role, agent in report.get("agents", {}).items()},
    }


def model_audit_events(report):
    if report.get("agents"):
        agents = ((role, agent.get("agent_id"), agent.get("llm_calls", []))
                  for role, agent in report["agents"].items())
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

    def execute(run_id, directory):
        nonlocal active
        sequence = 0

        def record(event):
            nonlocal sequence
            with lock:
                sequence += 1
                append_event(directory, {"seq": sequence, **public_event(event)})

        try:
            try:
                from live_workflow import run

                report = public_report(run(kernel, workers=4, on_event=record))
            except Exception as exc:
                # Backend responses and credentials stay server-side.
                record({"time": time.time(), "event": "RUN_ERROR", "error": type(exc).__name__})
                report = {"status": "failed", "finished_at": time.time(), "error_type": type(exc).__name__}
            with lock:
                temp = directory / "report.tmp"
                temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                temp.replace(directory / "report.json")
        finally:
            with lock:
                if active == run_id:
                    active = None

    @app.post("/api/runs", status_code=202)
    def start(request: Request):
        nonlocal active
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "Use application/json")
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
            threading.Thread(target=execute, args=(run_id, directory), daemon=True).start()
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
        return {"run_id": run_id, "source": "live", "status": status, "events": events, "report": report}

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
        return {"source": "archive", "date": "2026-11-07", "rows": [
            {"scenario": name, "serial": float(data["scenarios"][name]["multi1"]["median_seconds"]),
             "parallel": float(data["scenarios"][name]["multi4"]["median_seconds"]),
             "reduction": row["r"], "ci95": row["ci95"], "pairs": len(row["paired_trials"])}
            for name, row in data["parallel4_vs_parallel1"].items()
        ]}

    return app
