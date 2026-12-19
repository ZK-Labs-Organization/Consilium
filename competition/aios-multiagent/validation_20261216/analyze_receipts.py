"""Summarize preserved strict timing and collection receipts without inference."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    historical = base.parent / "validation_20261208/live-systemd-formal"
    summary = json.loads((historical / "summary.json").read_bytes())
    receipts = json.loads((historical / "receipts.json").read_bytes())
    valid = [pair for pair in summary["measurements"] if pair["savings_fraction"] is not None]
    failed = [row for row in receipts if row["pair"] and not row["correct"]]
    output = {"historical_failed_formal_runs": failed,
              "historical_paired_savings_fraction": summary["median_paired_savings_fraction"],
              "historical_stage_medians_seconds": {
                  mode: {stage: statistics.median(pair[mode]["stages"][stage]["span_seconds"] for pair in valid)
                         for stage in ("collection", "assessment", "peer_review")}
                  for mode in ("serial", "parallel")},
              "source_sha256": {name: hashlib.sha256((historical / name).read_bytes()).hexdigest()
                                for name in ("summary.json", "receipts.json", "tool-failures.json")},
              "additional_model_calls": 0}
    probe = base / "collection-records.zip"
    if probe.is_file():
        with zipfile.ZipFile(probe) as archive:
            rows = json.loads(archive.read("collection-probe.json"))
        output["collection_probe"] = []
        for row in rows:
            assert row["model_calls"] == 0
            tools = {}
            for key, evidence in row["evidence"].items():
                raw = evidence["raw"].get("data", {})
                inner = json.loads(raw["toolResultRaw"]) if raw.get("toolResultRaw") else {}
                tools[key] = {"observation_seconds": evidence["collected_until"] - evidence["collected_from"],
                              "backend_duration_ms": raw.get("duration"),
                              "command_duration_ms": inner.get("durationMs"),
                              "cache_hit": inner.get("cacheHit")}
            output["collection_probe"].append({"workers": row["workers"], "seconds": row["seconds"],
                "evidence_ids": sorted(row["evidence"]), "states": row["states"], "tools": tools})
        output["collection_probe_limitation"] = "Single ordered sweep; not an isolated causal comparison of fan-out."
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"failed_formal_runs": len(failed), "additional_model_calls": 0}))


if __name__ == "__main__":
    main()
