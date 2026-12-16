"""Check the changed service collector on existing states without any inference."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
import requests
from adaptive_workflow import AdaptiveRun, DiagnosticRequest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--prepare-model", action="store_true")
    args = parser.parse_args()
    records = []
    for case in json.loads(args.cases.read_bytes()):
        run = AdaptiveRun(args.kernel, DiagnosticRequest(target_unit=case["unit"]))
        try:
            response = requests.get(args.kernel + "/integration/status", timeout=10)
            response.raise_for_status()
            run.identity = response.json()
            run.collect(["service_detail"], "single_observation_probe")
            service = run.evidence.get("E3", {})
            context = service.get("model_input", {})
            observed = service.get("facts", {}).get("unit_state")
            paths = context.get("path_evidence", [])
            passed = (observed == case["expected"] and context.get("command", "").startswith("systemctl show ")
                      and run.model_count == 0 and run.tool_count == 1)
            if case["cause"] == "supported":
                passed = passed and len(paths) == 2 and {p["errno"] for p in paths} == {2, 20}
                passed = passed and context.get("path_evidence_source") == "unit_invocation_stderr"
            record = {"case": case["name"], "passed": bool(passed), "observed": observed,
                      "model_calls": run.model_count, "tool_calls": run.tool_count,
                      "evidence": service, "events": run.events}
            records.append(record)
            print(json.dumps({key: record[key] for key in ("case", "passed", "observed", "model_calls")}), flush=True)
        finally:
            run.close(run.agents)
    (args.out / "service-probe.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not records or not all(record["passed"] for record in records):
        raise SystemExit("service collector probe failed; skip model timing")
    if args.prepare_model:
        session = requests.Session()
        session.trust_env = False
        started = time.time()
        response = session.post(run.identity["model_endpoint"] + "/api/generate", json={
            "model": "qwen2.5:7b", "prompt": "", "stream": False, "keep_alive": "15m"}, timeout=60)
        response.raise_for_status()
        loaded = response.json()
        if not loaded.get("done") or loaded.get("eval_count", 0) != 0 or loaded.get("response"):
            raise SystemExit("model preload unexpectedly generated output; skip timing")
        (args.out / "model-preload.json").write_text(json.dumps({
            "started_at": started, "finished_at": time.time(), "model": loaded.get("model"),
            "done_reason": loaded.get("done_reason"), "eval_count": loaded.get("eval_count", 0),
            "prompt_eval_count": loaded.get("prompt_eval_count", 0)}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
