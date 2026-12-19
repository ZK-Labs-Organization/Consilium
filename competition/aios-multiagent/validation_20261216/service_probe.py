"""Check the changed service collector on existing states without any inference."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
import requests
from path_evidence import observed_blocker


def service_root_pairs(context):
    """Resolve current path components without using model output or fixture labels."""
    if context.get("path_evidence_source") != "unit_invocation_stderr":
        return []
    roots = []
    for row in context.get("path_evidence", []):
        target, code = row["operation_path"], row["errno"]
        blocker = observed_blocker(code, target, "unknown", row["components"], None)
        if blocker is None:
            return []
        roots.append((blocker, code))
    return sorted(roots)


def main():
    from adaptive_workflow import AdaptiveRun, DiagnosticRequest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--cases", type=Path)
    selection.add_argument("--oracle", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--prepare-model", action="store_true")
    args = parser.parse_args()
    records = []
    if args.oracle:
        oracle = json.loads(args.oracle.read_bytes())
        cases = [{"name": "strict_oracle_preflight", "unit": oracle["unit"], "expected": "failed",
                  "cause": "supported", "roots": oracle["roots"]}]
    else:
        cases = json.loads(args.cases.read_bytes())
    for case in cases:
        run = AdaptiveRun(args.kernel, DiagnosticRequest(target_unit=case["unit"]))
        try:
            response = requests.get(args.kernel + "/integration/status", timeout=10)
            response.raise_for_status()
            run.identity = response.json()
            run.collect(["service_detail"], "single_observation_probe")
            service = run.evidence.get("E3", {})
            context = service.get("model_input", {})
            observed = service.get("facts", {}).get("unit_state")
            roots = service_root_pairs(context)
            passed = (observed == case["expected"] and context.get("command", "").startswith("systemctl show ")
                      and run.model_count == 0 and run.tool_count == 1)
            if "roots" in case:
                expected_roots = sorted((row["path"], row["errno"]) for row in case["roots"])
                passed = passed and bool(expected_roots) and roots == expected_roots
            elif case["cause"] == "supported":
                passed = passed and len(roots) == 2 and {code for _, code in roots} == {2, 20}
            record = {"case": case["name"], "passed": bool(passed), "observed": observed,
                      "model_calls": run.model_count, "tool_calls": run.tool_count,
                      "observed_roots": roots, "evidence": service, "events": run.events}
            records.append(record)
            print(json.dumps({key: record[key] for key in ("case", "passed", "observed", "model_calls")}), flush=True)
        finally:
            run.close(run.agents)
    name = "oracle-service-probe.json" if args.oracle else "service-probe.json"
    (args.out / name).write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
