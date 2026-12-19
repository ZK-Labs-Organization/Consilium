"""Exercise the workbench API against three isolated real Kylin service states."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integration"))
from dashboard import create_app
from fastapi.testclient import TestClient


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    summary = []
    with TestClient(create_app(), base_url="http://localhost") as api:
        for case in cases:
            launch = api.post("/api/runs", json={"scenario_id": "live",
                "diagnosis": {"domains": ["service"], "target_unit": case["unit"]}})
            launch.raise_for_status()
            url = "/api/runs/" + launch.json()["run_id"]
            deadline = time.monotonic() + 180
            while True:
                response = api.get(url)
                response.raise_for_status()
                snapshot = response.json()
                if snapshot["status"] != "running":
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError(case["name"])
                time.sleep(0.5)
            audit = api.get(url + "/audit")
            audit.raise_for_status()
            assert audit.json() == snapshot
            report = snapshot.get("report") or {}
            final = report.get("final", {})
            observed = final.get("observed_target", {})
            events = [e["evidence"] for e in snapshot["events"] if e.get("event") == "EVIDENCE"]
            service = next((e for e in events if e["source_scope"] == "service_detail"), {})
            source = service.get("facts", {}).get("path_evidence_source")
            chain = final.get("evidence_chain", [])
            confirmed = [(item.get("path"), item.get("errno"), item.get("operation_path")) for item in chain]
            passed = (snapshot["status"] == "passed" and observed.get("status") == case["expected"]
                      and final.get("cause_status") == case["cause"] and final.get("write_authorized") is False
                      and bool(service) and bool(service.get("raw_sha256")))
            verification = final.get("evidence_verification", {})
            expected_verification = {"supported": "verified", "not_applicable": "not_applicable",
                                     "unresolved": "rejected"}[case["cause"]]
            passed = passed and (verification.get("status") == expected_verification
                                 and verification.get("additional_model_calls") == 0
                                 and len(verification.get("input_sha256", "")) == 64
                                 and any(event.get("event") == "EVIDENCE_VERIFICATION"
                                         and event.get("input_sha256") == verification["input_sha256"]
                                         for event in snapshot["events"]))
            if "path" in case:
                passed = passed and source == "unit_invocation_stderr" and (
                    case["path"], case["errno"], case["operation_path"]) in confirmed
            if case["cause"] == "unresolved":
                passed = passed and final.get("needs_human_review") is True and not chain
            row = {"case": case["name"], "unit": case["unit"], "expected": case["expected"],
                   "status": snapshot["status"], "observed": observed, "cause_status": final.get("cause_status"),
                   "path_evidence_source": source, "cause_origin": final.get("cause_origin"), "needs_human_review": final.get("needs_human_review"),
                   "write_authorized": final.get("write_authorized"), "path_chain": chain, "evidence_verification": verification, "passed": bool(passed)}
            write(args.out / f"{case['name']}.json", snapshot)
            summary.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    write(args.out / "contest-smoke-summary.json", summary)
    return 0 if len(summary) == 3 and all(row["passed"] for row in summary) else 2


if __name__ == "__main__":
    raise SystemExit(main())
