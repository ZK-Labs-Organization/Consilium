"""Audit archived Consilium metrics without calling a model or changing the original evidence."""

import argparse
import hashlib
import json
from pathlib import Path
import statistics

INITIAL = ("disk", "log", "service", "safety")
REVIEWS = ("disk_to_log", "log_to_service", "service_to_safety")
SCENARIOS = ("inventory", "image_cache", "partial_window", "no_fault",
             "service_permission", "permission_holdout")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def retrieval_audit(path):
    evaluation = read(path)
    rows = []
    for case in evaluation["results"]:
        candidates = [row["sha"] for row in case["candidate_search"]["top_candidates"]]
        if not candidates or len(set(candidates)) != len(candidates):
            raise ValueError(f"{case['case_id']}: empty or duplicate candidates")
        truth = case["evaluation"]["root_cause_commit"]
        chosen = case["normalized_predicted_commit"]
        rank = candidates.index(truth) + 1 if truth in candidates else None
        hit = chosen == truth
        if hit != case["evaluation"]["commit_correct"]:
            raise ValueError(f"{case['case_id']}: archived hit does not match its SHA")
        rows.append({"case": case["case_id"], "ground_truth": truth, "retrieval_rank": rank,
                     "shortlist_size": len(candidates), "retrieval_top1": candidates[0],
                     "agent_prediction": chosen, "agent_hit": hit})
    if len(rows) != evaluation["cases_completed"] or len(rows) != evaluation["accuracy_denominator"]:
        raise ValueError("the archived cohort is incomplete")
    return {"source_sha256": sha(path), "cases": len(rows),
            "retrieval_top1_hits": sum(row["retrieval_rank"] == 1 for row in rows),
            "retrieval_shortlist_hits": sum(row["retrieval_rank"] is not None for row in rows),
            "agent_hits": sum(row["agent_hit"] for row in rows), "rows": rows}


def phase_times(sample):
    def times(event):
        pairs = [(row["task"], row["time"]) for row in sample["events"] if row["event"] == event]
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate task transition")
        return result
    starts, ends = times("START"), times("SUCCEEDED")
    if any(starts[task] > ends[task] for task in (*INITIAL, *REVIEWS)):
        raise ValueError("task timestamps are not monotonic")
    calls = [call for role in sample["agent_runtime"].values() for call in role["llm_calls"]]
    initial_calls = [call for call in calls if call["task_id"] in INITIAL]
    review_calls = [call for call in calls if call["task_id"] == REVIEWS[0]]
    return {
        "initial_dispatch_to_completion_seconds": max(ends[task] for task in INITIAL)
                                                   - min(starts[task] for task in INITIAL),
        "review_dispatch_to_completion_seconds": ends[REVIEWS[-1]] - starts[REVIEWS[0]],
        "reviews_overlap": any(starts[b] < ends[a] for a, b in zip(REVIEWS, REVIEWS[1:])),
        "initial_and_first_review_requests_overlap": any(
            max(initial["started_at"], review["started_at"]) < min(initial["finished_at"], review["finished_at"])
            for initial in initial_calls for review in review_calls),
        "model_calls": len(calls),
        "model_outputs_rejected_by_contract": sum(call["validation_status"] == "REJECTED" for call in calls),
    }


def schedule_audit(base):
    folders = {name: base / "paired-benchmark-30pairs" / name for name in SCENARIOS}
    folders["dual_cause"] = base / "paired-benchmark-retry" / "dual_cause"
    values = {1: [], 4: []}
    audit_rows = []
    for name, folder in folders.items():
        summary = read(folder / "benchmark-summary.json")
        for row in summary["records"]:
            if row["phase"] != "measurement":
                continue
            record = folder / Path(row["record"]).name
            sample = read(record)
            if sample["status"] != "passed" or sample["score"]["scenario_pass"] is not True:
                raise ValueError(f"{record}: expected a complete archived measurement")
            phases = phase_times(sample)
            values[row["workers"]].append(phases)
            audit_rows.append({"scenario": name, "pair": row["pair"], "workers": row["workers"],
                               "record": record.relative_to(base).as_posix(), "sha256": sha(record),
                               **phases})
    return {
        "groups": {str(workers): {"samples": len(rows),
                                 "median_initial_dispatch_to_completion_seconds": statistics.median(
                                     row["initial_dispatch_to_completion_seconds"] for row in rows),
                                 "median_review_dispatch_to_completion_seconds": statistics.median(
                                     row["review_dispatch_to_completion_seconds"] for row in rows),
                                 "review_chain_overlap_runs": sum(row["reviews_overlap"] for row in rows),
                                 "initial_and_first_review_requests_overlap_runs": sum(
                                     row["initial_and_first_review_requests_overlap"] for row in rows),
                                 "model_calls": sum(row["model_calls"] for row in rows),
                                 "model_outputs_rejected_by_contract": sum(
                                     row["model_outputs_rejected_by_contract"] for row in rows)}
                   for workers, rows in values.items()},
        "rows": audit_rows,
    }


def main():
    default = Path(__file__).resolve().parents[1] / "validation_20261128/candidate-f0cb36c"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=default)
    args = parser.parse_args()
    public = args.archive / "live/public_dataset/public-dataset-evaluation.json"
    report = {"protocol": "post-hoc-archived-metric-audit-v1",
              "archived_evaluation": retrieval_audit(public),
              "archived_scheduling": schedule_audit(args.archive)}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
