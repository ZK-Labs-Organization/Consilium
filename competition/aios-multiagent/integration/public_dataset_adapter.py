"""Read pinned public RootCauseBench incidents without exposing answer labels."""
from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
DATA_ROOT = HERE.parent / "public_data" / "rootcausebench"
CASE_IDS = (
    "checkout-latency-n-plus-one",
    "inventory-connection-pool-exhaustion",
    "logging-debug-disk-fill",
    "payment-nil-deref-panic",
)
ROLE_REFS = {"disk": "E1", "log": "E2", "service": "E3", "safety": "E4"}
STOPWORDS = {"the", "and", "for", "with", "from", "that", "this", "service", "request",
             "metric", "value", "timestamp", "error", "info", "warn", "debug", "json", "http"}


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _time(value):
    if not isinstance(value, str):
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _metric_summary(path: Path):
    groups = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            try:
                value = float(row["value"])
            except (KeyError, TypeError, ValueError):
                continue
            key = (row.get("service", ""), row.get("metric", ""))
            groups.setdefault(key, []).append({"timestamp": row.get("timestamp", ""), "value": value})

    summary = []
    for (service, metric), points in groups.items():
        points.sort(key=lambda point: _time(point["timestamp"]))
        width = max(1, min(5, len(points) // 5))
        baseline = sum(point["value"] for point in points[:width]) / width
        recent = sum(point["value"] for point in points[-width:]) / width
        peak = max(points, key=lambda point: point["value"])
        summary.append({"service": service, "metric": metric, "samples": len(points),
                        "first": points[0], "last": points[-1],
                        "early_mean": round(baseline, 6), "late_mean": round(recent, 6),
                        "peak": peak})
    summary.sort(key=lambda item: (item["service"], item["metric"]))
    return summary


def _log_samples(path: Path, limit=24):
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            rows.append({"line": line_number, "raw": line[:500]})
            continue
        message = value.get("msg", value.get("message", value.get("body", "")))
        rows.append({"line": line_number, "timestamp": value.get("timestamp"),
                     "service": value.get("service"),
                     "severity": value.get("severity_text", value.get("level", "")),
                     "message": str(message)[:700]})
    rank = {"FATAL": 0, "CRITICAL": 1, "ERROR": 2, "PANIC": 2,
            "WARN": 3, "WARNING": 3, "INFO": 4, "DEBUG": 5}
    rows.sort(key=lambda row: (rank.get(str(row.get("severity", "")).upper(), 6),
                               _time(row.get("timestamp")), row["line"]))
    return {"total_records": len(rows), "selected_records": min(limit, len(rows)),
            "samples": rows[:limit]}


def _trace_summary(path: Path, limit=16):
    traces = _json(path)
    if not isinstance(traces, list):
        raise ValueError("public trace snapshot must be a JSON array")
    selected = sorted(traces,
                      key=lambda row: float(row.get("duration_ms", 0) or 0), reverse=True)[:limit]
    return {"total_spans": len(traces), "slowest_spans": selected}


def _tokens(value):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(value)).lower()
    raw = re.findall(r"[a-z][a-z0-9_]{2,}", text)
    tokens = set()
    for item in raw:
        tokens.add(item)
        tokens.update(part for part in item.split("_") if len(part) >= 3)
    return {item for item in tokens if item not in STOPWORDS and not item.isdigit()}


def rank_candidate_commits(commits, role_inputs, limit=8):
    """Lexically retrieve change evidence; scores are not probabilities or labels."""
    evidence_text = json.dumps({key: role_inputs[key] for key in ("E1", "E2")}, ensure_ascii=False)
    evidence_terms = _tokens(evidence_text)
    documents = []
    for commit in commits:
        body = " ".join((str(commit.get("message", "")),
                         " ".join(commit.get("files_changed", []) or []),
                         str(commit.get("diff", ""))))
        documents.append((commit, body, _tokens(body)))
    count = max(1, len(documents))
    frequencies = Counter(term for _, _, terms in documents for term in terms)
    ranked = []
    for commit, body, terms in documents:
        matches = terms & evidence_terms
        score = sum((1 + math.log(count / (1 + frequencies[term]))) for term in matches)
        score /= math.sqrt(max(1, len(terms)))
        ranked.append({"sha": commit.get("sha"), "lexical_score": round(score, 4),
                       "matched_terms": sorted(matches)[:24], "message": commit.get("message", ""),
                       "files_changed": commit.get("files_changed", []),
                       "diff_excerpt": str(commit.get("diff", ""))[:1200]})
    ranked.sort(key=lambda item: (-item["lexical_score"], str(item.get("sha", ""))))
    return {"method": "TF-IDF style token overlap between alert/log/metric evidence and commit message/files/diff",
            "interpretation": "retrieval aid only; score is not a causal probability and does not use labels or deployment recency",
            "top_candidates": ranked[:limit]}


def load_public_case(case_id: str, root: Path | None = None):
    """Return four role-scoped inputs and provenance; never read `answers/`."""
    if case_id not in CASE_IDS:
        raise ValueError("case is not in the pinned public dataset subset")
    case_root = (root or DATA_ROOT / case_id).resolve()
    if case_root.name != case_id or case_root.parent != DATA_ROOT.resolve():
        raise ValueError("public case path escaped the pinned dataset directory")
    input_dir = case_root / "input"
    required = ("alert.json", "logs.ndjson", "metrics.csv", "traces.json", "patterns.json",
                "commits.json", "deploys.json", "flags.json")
    if not all((input_dir / name).is_file() for name in required):
        raise FileNotFoundError("public case is missing one or more pinned input files")

    alert = _json(input_dir / "alert.json")
    metrics = _metric_summary(input_dir / "metrics.csv")
    logs = _log_samples(input_dir / "logs.ndjson")
    traces = _trace_summary(input_dir / "traces.json")
    commits = _json(input_dir / "commits.json")
    deploys = _json(input_dir / "deploys.json")
    flags = _json(input_dir / "flags.json")
    patterns = _json(input_dir / "patterns.json")
    if not all(isinstance(value, list) for value in (commits, deploys, flags, patterns)):
        raise ValueError("public incident context files must contain JSON arrays")

    commit_context = []
    for commit in commits:
        commit_context.append({key: commit.get(key) for key in
                               ("sha", "author", "timestamp", "message", "files_changed", "diff")})
    deploy_context = [{key: deploy.get(key) for key in ("timestamp", "service", "commit_sha", "version")}
                      for deploy in deploys]
    provenance = _json(case_root / "source.json")
    input_hashes = {name: _digest(input_dir / name) for name in required}

    role_inputs = {
        "E1": {"source": "alert and metrics", "alert": alert, "metrics": metrics},
        "E2": {"source": "sampled public logs and pattern summaries", "alert": alert,
               "logs": logs, "patterns": patterns},
        "E3": {"source": "traces, deploy timeline, and public change context", "alert": alert,
               "traces": traces, "commits": commit_context, "deploys": deploy_context},
        "E4": {"source": "feature flags and read-only evaluation boundary", "alert": alert,
               "flags": flags, "rules": ["analyze supplied data only", "no tools or writes",
                                          "distinguish evidence from hypothesis"]},
    }
    candidate_search = rank_candidate_commits(commit_context, role_inputs)
    role_inputs["E3"]["candidate_search"] = candidate_search
    return {"case_id": case_id, "case_root": str(case_root), "provenance": provenance,
            "input_hashes": input_hashes, "role_inputs": role_inputs,
            "counts": {"metric_series": len(metrics), "log_records": logs["total_records"],
                       "trace_spans": traces["total_spans"], "commits": len(commits),
                       "deploys": len(deploys), "flags": len(flags)}}


def load_answer_after_inference(case_root: Path):
    """Read the separately stored answer key only after a model result exists."""
    answer_path = case_root / "answers" / "ground_truth.json"
    if not answer_path.is_file():
        raise FileNotFoundError("the separately stored public ground truth is missing")
    return _json(answer_path)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASE_IDS, action="append")
    args = parser.parse_args()
    for case_id in args.case or CASE_IDS:
        case = load_public_case(case_id)
        print(json.dumps({"case": case_id, "counts": case["counts"],
                          "input_sha256": case["input_hashes"],
                          "role_input_bytes": {ref: len(json.dumps(value, ensure_ascii=False))
                                               for ref, value in case["role_inputs"].items()}},
                         ensure_ascii=False))
