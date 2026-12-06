"""Run and score the published dual-root fixture with a real local AIOS model."""
import argparse
import hashlib
import json
from pathlib import Path

from benchmark_scenario import execute, source_head
import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    fixture = project / "fixtures_v2/dual_cause_pressure_001/scenario.json"
    identity = requests.get(args.kernel + "/integration/status", timeout=10)
    identity.raise_for_status()
    endpoint = identity.json()["model_endpoint"]
    model = requests.get(endpoint + "/api/tags", timeout=10)
    model.raise_for_status()
    resolved = next(row for row in model.json()["models"] if row["name"] == "qwen2.5:7b")
    scenario = json.loads(fixture.read_text(encoding="utf-8"))
    record = execute(scenario, fixture, args.kernel, 4, args.output, "replay")
    audit_path = Path(record["record"])
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    questions = {row["message_id"]: row for row in audit.get("messages", []) if row["type"] == "question"}
    links = [row["reply_to"] for row in audit.get("messages", []) if row["type"] == "reply"]
    passed = (record["scenario_pass"] and len(questions) == 3 and sorted(links) == sorted(questions)
              and len(audit.get("agent_runtime", {})) == 4
              and audit.get("final", {}).get("write_authorized") is False)
    report = {
        "mode": "fixed_evidence_replay",
        "source_commit": source_head(project.parents[1]),
        "model": resolved["name"],
        "model_digest": resolved["digest"],
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "workflow_seconds": record["duration_seconds"],
        "four_roles": sorted(audit.get("agent_runtime", {})),
        "reply_to": links,
        "audit": audit_path.name,
        "diagnosis": audit.get("final"),
        "passed": passed,
    }
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
