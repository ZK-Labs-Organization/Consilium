"""Measure collection fan-out without issuing any model requests."""
import argparse
import json
import os
from unittest.mock import patch
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
import requests
from adaptive_workflow import AdaptiveRun, DiagnosticRequest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--workers", type=int, nargs="+", choices=(1, 2, 4), default=[4, 1, 2])
    parser.add_argument("--compare-service-priority", action="store_true")
    args = parser.parse_args()
    measurements = []
    conditions = ([(4, flag) for flag in (False, True, True, False)]
                  if args.compare_service_priority else [(workers, False) for workers in args.workers])
    for workers, prioritize in conditions:
        request = DiagnosticRequest.parse({"target_unit": args.unit,
            "domains": ["disk", "log", "service", "safety"]})
        run = AdaptiveRun(args.kernel, request, workers=workers)
        try:
            response = requests.get(args.kernel + "/integration/status", timeout=10)
            response.raise_for_status()
            run.identity = response.json()
            started = time.perf_counter()
            with patch.dict(os.environ, {"AIOS_PRIORITIZE_SERVICE_OBSERVATION": str(int(prioritize))}):
                run.collect(["disk", "log", "service_detail", "safety"], "collection_only_probe")
            seconds = time.perf_counter() - started
            row = {"workers": workers, "service_priority": prioritize, "seconds": seconds, "model_calls": run.model_count,
                   "tool_calls": run.tool_count, "states": run.states,
                   "evidence": run.evidence, "events": run.events}
            assert run.model_count == 0
            measurements.append(row)
            print(json.dumps({"workers": workers, "service_priority": prioritize, "seconds": round(seconds, 3),
                "evidence_ids": sorted(run.evidence), "states": run.states,
                "tools": {key: round(value["collected_until"] - value["collected_from"], 3)
                          for key, value in run.evidence.items()}, "model_calls": 0}), flush=True)
        finally:
            run.close(run.agents)
    (args.out / "collection-probe.json").write_text(
        json.dumps(measurements, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
