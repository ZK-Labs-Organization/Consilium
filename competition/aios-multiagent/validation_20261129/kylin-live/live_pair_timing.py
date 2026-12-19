"""Small paired live-observation timing experiment against one Kylin backend."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integration"))
from live_workflow import run
from adaptive_workflow import DiagnosticRequest, run as diagnose


def oracle_match(report, oracle):
    final = report.get("final", {})
    target = final.get("observed_target", {})
    roots = sorted((root["path"], root["errno"]) for root in final.get("root_candidates", []))
    chain = sorted((row["path"], row["errno"]) for row in final.get("evidence_chain", []))
    wanted = sorted((row["path"], row["errno"]) for row in oracle["roots"])
    messages = {row["message_id"]: row for row in report.get("messages", [])}
    peer_exchanges = [row for row in messages.values()
                      if row["type"] == "reply" and row["message_id"].startswith("peer_")
                      and row.get("current_evidence") and row.get("review_valid")
                      and row.get("reply_to") in messages]
    return (report.get("status") == "passed" and target.get("unit") == oracle["unit"]
            and target.get("status") == "failed" and final.get("cause_status") == "supported"
            and roots == chain == wanted and len(peer_exchanges) == 3
            and final.get("write_authorized") is False)


def workload(report):
    return {
        "actions": sorted(row["action"] for agent in report.get("agents", {}).values()
                          for row in agent.get("tool_calls", [])),
        "model_routes": sorted((row["task"], row["model"])
                               for row in report.get("events", []) if row["event"] == "MODEL_ROUTE"),
    }


def measured_stages(report):
    starts = {}
    spans = {}
    for event in report.get("events", []):
        kind, task = event["event"], event.get("task")
        if kind == "START":
            starts[task] = event
        elif kind in ("SUCCEEDED", "FAILED") and task in starts:
            start = starts.pop(task)
            phase = start["phase"]
            group = "peer_review" if task.startswith("peer_") else (
                "collection" if phase == "collection" else "assessment")
            spans.setdefault(group, []).append((start["time"], event["time"]))
    return {group: {
        "span_seconds": max(end for _, end in rows) - min(start for start, _ in rows),
        "submitted_to_completion_sum_seconds": sum(end - start for start, end in rows),
        "tasks": len(rows),
    } for group, rows in spans.items()}


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--pairs", type=int, choices=range(1, 13), default=3)
    parser.add_argument("--warmup", action="store_true")
    parser.add_argument("--parallel-first", action="store_true")
    parser.add_argument("--parallel-only", action="store_true", help="one correctness and overlap check, without a timing claim")
    parser.add_argument("--oracle", type=Path, help="independently witnessed two-root live case")
    args = parser.parse_args()
    oracle = None
    if args.oracle:
        raw = args.oracle.read_bytes()
        oracle = json.loads(raw)
        expected_interventions = {"both_present": 2, "only_first": 1, "only_second": 1, "neither": 0}
        roots = oracle.get("roots", [])
        if (len(roots) != 2 or len({row["path"] for row in roots}) != 2
                or oracle.get("intervention_failure_counts") != expected_interventions):
            parser.error("the oracle requires two distinct roots and the four verified interventions")
        request = DiagnosticRequest.parse({
            "target_unit": oracle["unit"], "domains": ["disk", "log", "service", "safety"],
            "model_calls": 8, "output_tokens": 3072,
        })
    if args.parallel_only and (not oracle or args.warmup):
        parser.error("--parallel-only requires --oracle and no --warmup")
    args.output_dir.mkdir()
    if oracle:
        write(args.output_dir / "protocol.json", {
            "oracle": oracle, "oracle_sha256": hashlib.sha256(raw).hexdigest(),
            "scope": "fresh live observations with a fixed independent correctness oracle",
            "pairs_requested": args.pairs, "warmup": args.warmup, "parallel_first": args.parallel_first,
        })
    if args.parallel_only:
        data = diagnose(args.kernel, request, workers=4)
        write(args.output_dir / "parallel-check.json", data)
        events = data["events"]
        collection_tasks = {e["task"] for e in events if e["event"] == "START" and e.get("phase") == "collection"}
        last_collection = max((e["time"] for e in events if e["event"] in ("SUCCEEDED", "FAILED")
                               and e.get("task") in collection_tasks), default=float("inf"))
        overlapped = [e["phase"] for e in events if e["event"] == "MODEL_REQUEST"
                      and e.get("phase", "").startswith("peer_") and e["time"] < last_collection]
        budget = data["strategy"]["budget"]
        summary = {"scope": "one live parallel correctness and overlap check",
                   "correct": oracle_match(data, oracle), "workload": workload(data),
                   "seconds": data["finished_at"] - data["started_at"],
                   "stages": measured_stages(data), "peer_requests_before_collection_ended": overlapped,
                   "model_calls": budget["model_calls"], "tool_calls": budget["tool_calls"]}
        write(args.output_dir / "summary.json", summary)
        print(json.dumps(summary), flush=True)
        return 0 if summary["correct"] and overlapped and budget["model_calls"] == budget["tool_calls"] == 4 else 2
    measurements = []
    warmup = None
    for pair in range(0 if args.warmup else 1, args.pairs + 1):
        order = (1, 4) if pair % 2 else (4, 1)
        if args.parallel_first:
            order = tuple(reversed(order))
        grouped = {}
        for workers in order:
            filename = f"pair-{pair:02d}-w{workers}.json"
            started = time.perf_counter()
            try:
                data = (diagnose(args.kernel, request, workers=workers) if oracle
                        else run(args.kernel, workers))
            except Exception as error:
                data = {"status": "failed", "error": f"{type(error).__name__}: {error}"[:1000]}
            workflow_seconds = time.perf_counter() - started
            data["workflow_wall_seconds"] = workflow_seconds
            write(args.output_dir / filename, data)
            seconds = (data["finished_at"] - data["started_at"]
                       if "finished_at" in data and "started_at" in data else None)
            grouped[workers] = {"status": data["status"], "seconds": seconds,
                                **({"correct": oracle_match(data, oracle), "workload": workload(data),
                                    "stages": measured_stages(data)}
                                   if oracle else {}),
                                "workflow_wall_seconds": workflow_seconds, "record": filename}
            print(json.dumps({"pair": pair, "workers": workers, **grouped[workers]}), flush=True)
        serial, parallel = grouped[1], grouped[4]
        comparable = (not oracle or (serial["correct"] and parallel["correct"]
                                     and serial["workload"] == parallel["workload"]))
        savings = (1 - parallel["seconds"] / serial["seconds"]
                   if comparable and all(row["status"] == "passed" and row["seconds"] for row in grouped.values())
                   else None)
        measurement = {"pair": pair, "order": order, "serial": serial, "parallel": parallel,
                       "savings_fraction": savings,
                       "wall_savings_fraction": (1 - parallel["workflow_wall_seconds"] / serial["workflow_wall_seconds"]
                                                 if savings is not None else None)}
        if pair == 0:
            warmup = measurement
        else:
            measurements.append(measurement)
    successful = [row for row in measurements if row["savings_fraction"] is not None]
    summary = {
        "scope": ("oracle-scored live observations with matching workloads" if oracle
                  else "exploratory live observations; inputs sampled anew"),
        "pairs_requested": args.pairs, "pairs_passed": len(successful),
        "serial_median_seconds": statistics.median(row["serial"]["seconds"] for row in successful) if successful else None,
        "parallel_median_seconds": statistics.median(row["parallel"]["seconds"] for row in successful) if successful else None,
        "median_paired_savings_fraction": statistics.median(row["savings_fraction"] for row in successful) if successful else None,
        "median_paired_wall_savings_fraction": statistics.median(
            row["wall_savings_fraction"] for row in successful) if successful else None,
        "passes_20_percent_gate": len(successful) == args.pairs and all(
            statistics.median(row[key] for row in successful) >= 0.20
            for key in ("savings_fraction", "wall_savings_fraction")
        ),
        "warmup": warmup,
        "measurements": measurements,
    }
    write(args.output_dir / "summary.json", summary)
    print(json.dumps({key: val for key, val in summary.items() if key not in ("measurements", "warmup")}), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
