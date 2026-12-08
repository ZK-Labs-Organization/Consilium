"""Verify already proposed roots using only the observations supplied to each specialist."""
import argparse
import errno
import hashlib
import json
from pathlib import Path, PurePosixPath

from compare_conclusion import COOPERATIVE_ARM, FULL_ROLE_ARMS, decode_response
from capture_batch import write
from path_evidence import observed_blocker


def readonly_mount_for(target, observations):
    target_path = PurePosixPath(target)
    matches = []
    for observation in observations:
        if observation["operation_path"] != target:
            continue
        fields = observation["mount"].split(maxsplit=3)
        if len(fields) != 4 or not fields[0].startswith("/"):
            return None
        path = PurePosixPath(fields[0])
        if path not in (target_path, *target_path.parents):
            return None
        modes = set(fields[3].split(",")) & {"ro", "rw"}
        if len(modes) != 1:
            return None
        matches.append((path, "ro" in modes))
    if not matches:
        return None
    depth = max(len(path.parts) for path, _ in matches)
    deepest = {(path, readonly) for path, readonly in matches if len(path.parts) == depth}
    if len(deepest) != 1:
        return None
    path, readonly = deepest.pop()
    return str(path) if readonly else None


def verify_one(operation, candidate, evidence):
    targets = operation.get("paths", [])
    code = operation.get("errno")
    if len(targets) != 1 or candidate["errno"] != code or candidate["evidence_ref"] not in evidence:
        return None
    target = targets[0]
    path = PurePosixPath(target)
    if not path.is_absolute() or ".." in path.parts or str(path) != target:
        return None
    if code == errno.EROFS:
        blocker = readonly_mount_for(target, evidence.get("A1", []))
        ref, field = "A1", "mount_ref"
    elif code in (errno.EACCES, errno.ENOENT, errno.ENOTDIR):
        rows = [row["components"] for row in evidence.get("A3", []) if row["operation_path"] == target]
        if len(rows) != 1:
            return None
        components = rows[0]
        lineage = [str(part) for part in (*reversed(path.parents), path)]
        paths = [item["path"] for item in components]
        if paths != lineage[:len(paths)]:
            return None
        blocker = observed_blocker(code, target, operation["action"], components,
                                   evidence["E3"].get("effective_user"))
        ref, field = "A3", "path_ref"
    else:
        return None
    if blocker is None or candidate["path"] not in (target, blocker):
        return None
    return (
        {"path": blocker, "errno": code, "evidence_ref": ref},
        {"path": blocker, "operation_path": target, "errno": code,
         "status_ref": "E3", "operation_ref": "A2", field: ref},
    )


def user_payload(call):
    return json.loads(next(message["content"] for message in call["request"]["messages"]
                           if message["role"] == "user"))


def verified_conclusion(run):
    before = run.get("conclusion") or {}
    target = before.get("observed_target", {})
    if (run.get("status") != "passed" or before.get("cause_status") != "unresolved"
            or target.get("status") != "failed"):
        return None
    calls = run.get("calls", [])
    initials = [call for call in calls if call["phase"] == "initial_assessment" and call["accepted"]]
    reviews = [call for call in calls if call["phase"].startswith("operation_review_")]
    if len(initials) != 1 or len(reviews) != 2 or not all(call["accepted"] for call in reviews):
        return None
    unit = target.get("unit")
    full = user_payload(initials[0])["evidence"].get("A2") or {}
    operations = [operation for operation in full.get("operation_results", []) if "errno" in operation]
    if not unit or full.get("unit") != unit or len(operations) != 2:
        return None

    verified, chain, prior = [], [], []
    for index, operation in enumerate(operations, 1):
        matches = [call for call in reviews if call["phase"] == f"operation_review_{index}"]
        if len(matches) != 1:
            return None
        call = matches[0]
        scoped = user_payload(call)["evidence"]
        if (scoped.get("E3", {}).get("unit") != unit
                or scoped.get("A2", {}).get("unit") != unit
                or scoped["A2"].get("operation_results") != [operation]):
            return None
        report = decode_response(call["response"], sorted(scoped))
        proposals = report["root_candidates"]
        if report["state"] != "sufficient" or report["followup"] or len(proposals) != 1:
            return None
        checked = verify_one(operation, proposals[0], scoped)
        if checked is None:
            return None
        candidate, link = checked
        prior.append(proposals[0])
        verified.append(candidate)
        chain.append(link)

    accepted = run.get("assessment") or {}
    keys = {(candidate["path"], candidate["errno"]) for candidate in verified}
    if accepted.get("root_candidates") != prior or accepted.get("state") != "sufficient" or len(keys) != len(operations):
        return None

    return {**before, "cause_status": "supported", "root_candidates": verified, "evidence_chain": chain}, prior


def derive(source, output):
    protocol = json.loads((source / "protocol.json").read_bytes())
    if tuple(protocol["arms"]) not in (FULL_ROLE_ARMS, COOPERATIVE_ARM):
        raise ValueError("use original predictions from the matched-role study")
    records = sorted(source.glob("h*.json"))
    if not records:
        raise ValueError("no original prediction records")
    output.mkdir()
    source_hashes = {}
    for original in records:
        raw = original.read_bytes()
        source_hashes[original.name] = hashlib.sha256(raw).hexdigest()
        case = json.loads(raw)
        for run in case["arms"].values():
            checked = verified_conclusion(run)
            if checked is None:
                continue
            after, candidates = checked
            run["events"].append({"event": "VERIFY_OPERATION_ROOTS",
                                  "model_candidates": candidates, "prior_conclusion": run["conclusion"]})
            run["conclusion"] = after
            run["assessment"] = {**run["assessment"], "root_candidates": after["root_candidates"],
                                 "evidence_refs": sorted(set(run["assessment"]["evidence_refs"])
                                                         | {row["evidence_ref"] for row in after["root_candidates"]})}
        write(output / original.name, case)
    write(output / "protocol.json", {**protocol, "root_verification": {
        "verifier_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "prediction_files_sha256": source_hashes,
        "uses_ground_truth": False,
        "additional_model_calls": 0,
    }})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    derive(args.source, args.out)
